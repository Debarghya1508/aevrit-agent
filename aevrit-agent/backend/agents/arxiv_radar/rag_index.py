"""Full-PDF ingestion & grounded local RAG over arXiv preprints (SQLite FTS5 + pypdf).

Safety & hygiene:
- Downloads PDFs strictly into `data/papers/arxiv/<safe_arxiv_id>.pdf`.
- Sanitizes filenames for Windows safety (replaces `/` with `_`, enforces `^[A-Za-z0-9._-]+$`).
- Enforces hard 25 MB download cap and validates `%PDF-` magic header.
- Atomic FTS5 re-index cleanup: deletes BOTH `preprint_chunks_fts` and `preprint_chunks`
  rows for `preprint_id` inside the same transaction before inserting fresh chunks.
- Sanitizes FTS5 queries so hyphens/colons/operators never trigger SQLite `OperationalError`.
- Empty-hit refusal: returns `"No grounded passages found"` without invoking the LLM.
"""
from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from pypdf import PdfReader
from sqlalchemy import delete, select, text

from backend.core.configuration import get_settings
from backend.database.models import ArxivPreprint, PreprintChunk
from backend.database.session import session_scope
from backend.llm_router import LLMRouter

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 25 * 1024 * 1024  # 25 MB hard cap
CHUNK_SIZE = 800
CHUNK_OVERLAP = 120
USER_AGENT = "AEVRIT-JARVIS-ResearchRadar/1.0 (local-research-assistant; polite-access)"
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_FTS5_STOP_OPS = {"and", "or", "not", "near"}


def sanitize_arxiv_filename(arxiv_id: str) -> str:
    """Produce a Windows-safe, path-traversal-proof PDF filename `<safe_id>.pdf`."""
    raw = (arxiv_id or "").strip()
    if not raw:
        raise ValueError("Empty arxiv_id cannot be converted to a filename.")
    # Replace legacy category slashes (e.g. `hep-th/9901001` -> `hep-th_9901001`).
    safe = raw.replace("/", "_").replace("\\", "_")
    safe = re.sub(r"\.\.+", "_", safe)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", safe).strip("._-")
    if not safe:
        raise ValueError(f"Invalid arxiv_id for filename: '{arxiv_id}'.")
    filename = safe if safe.lower().endswith(".pdf") else f"{safe}.pdf"
    if not _SAFE_NAME_RE.fullmatch(filename):
        raise ValueError(f"Sanitized filename failed validation: '{filename}'.")
    return filename


def sanitize_fts5_query(query: str) -> str:
    """Sanitize arbitrary user text into a safe SQLite FTS5 MATCH expression."""
    tokens = re.findall(r"[A-Za-z0-9]+", (query or "").lower())
    filtered = [t for t in tokens if len(t) >= 2 and t not in _FTS5_STOP_OPS]
    if not filtered:
        # Fall back to single alphanumeric tokens if query was very short.
        filtered = [t for t in tokens if t and t not in _FTS5_STOP_OPS]
    # Deduplicate preserving order
    unique: list[str] = []
    seen: set[str] = set()
    for t in filtered:
        if t not in seen:
            seen.add(t)
            unique.append(f'"{t}"')
    return " OR ".join(unique[:16])


def _chunk_text(page_text: str, *, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    clean = re.sub(r"\s+", " ", (page_text or "")).strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]
    chunks: list[str] = []
    step = max(1, chunk_size - overlap)
    start = 0
    while start < len(clean):
        end = start + chunk_size
        piece = clean[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(clean):
            break
        start += step
    return chunks


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


async def download_preprint_pdf(
    pdf_url: str,
    arxiv_id: str,
    *,
    dest_dir: Path | None = None,
    max_bytes: int = MAX_PDF_BYTES,
    http_client: httpx.AsyncClient | None = None,
) -> Path:
    """Download an arXiv PDF safely with 25 MB cap and `%PDF-` header validation."""
    if not pdf_url or not pdf_url.strip():
        raise ValueError("Missing pdf_url for arXiv preprint download.")
    url = pdf_url.strip()
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]

    target_dir = (dest_dir or get_settings().papers_arxiv_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = sanitize_arxiv_filename(arxiv_id)
    dest_path = (target_dir / filename).resolve()
    if dest_path.parent != target_dir:
        raise ValueError("Path traversal detected in arXiv PDF destination.")

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=45.0, follow_redirects=True)
    tmp_path = dest_path.with_suffix(".pdf.part")
    total = 0
    header_checked = False
    try:
        async with client.stream("GET", url, headers={"User-Agent": USER_AGENT}) as resp:
            resp.raise_for_status()
            with tmp_path.open("wb") as fh:
                async for chunk in resp.aiter_bytes(chunk_size=65536):
                    if not chunk:
                        continue
                    if not header_checked:
                        if not chunk.startswith(b"%PDF-"):
                            raise ValueError(
                                f"Downloaded file for {arxiv_id} is not a valid PDF (missing %PDF- header)."
                            )
                        header_checked = True
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(
                            f"PDF for {arxiv_id} exceeds maximum allowed size ({max_bytes} bytes)."
                        )
                    fh.write(chunk)
        if not header_checked or total < 5:
            raise ValueError(f"Downloaded PDF for {arxiv_id} is empty or invalid.")
        tmp_path.replace(dest_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    finally:
        if owns_client:
            await client.aclose()

    return dest_path


def index_preprint_pdf(preprint_id: int, pdf_path: Path | str) -> dict[str, Any]:
    """Extract page-by-page chunks with `pypdf` and atomically refresh `preprint_chunks` + FTS5."""
    path = Path(pdf_path).resolve()
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Preprint PDF not found: {path}")
    with path.open("rb") as fh:
        magic = fh.read(5)
    if magic != b"%PDF-":
        raise ValueError(f"File '{path.name}' is not a valid PDF (missing %PDF- header).")

    reader = PdfReader(str(path))
    extracted_chunks: list[tuple[int, int, str]] = []
    global_idx = 0
    for page_num, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception as exc:
            logger.warning("Failed to extract page %s from %s: %s", page_num, path.name, exc)
            page_text = ""
        for piece in _chunk_text(page_text):
            extracted_chunks.append((page_num, global_idx, piece))
            global_idx += 1

    now = datetime.now(timezone.utc)
    with session_scope() as session:
        preprint = session.get(ArxivPreprint, preprint_id)
        if preprint is None:
            raise LookupError(f"ArxivPreprint {preprint_id} not found.")

        # Atomic cleanup: remove BOTH FTS5 rows and PreprintChunk rows for this preprint_id
        # inside the same transaction before inserting fresh chunks.
        session.execute(
            text("DELETE FROM preprint_chunks_fts WHERE preprint_id = :pid"),
            {"pid": preprint_id},
        )
        session.execute(
            delete(PreprintChunk).where(PreprintChunk.preprint_id == preprint_id)
        )

        inserted = 0
        for page_num, chunk_idx, content in extracted_chunks:
            chunk_row = PreprintChunk(
                preprint_id=preprint.id,
                page_number=page_num,
                chunk_index=chunk_idx,
                content=content,
            )
            session.add(chunk_row)
            session.flush()
            session.execute(
                text(
                    "INSERT INTO preprint_chunks_fts (chunk_id, preprint_id, arxiv_id, title, content) "
                    "VALUES (:cid, :pid, :aid, :title, :content)"
                ),
                {
                    "cid": chunk_row.id,
                    "pid": preprint.id,
                    "aid": preprint.arxiv_id,
                    "title": preprint.title,
                    "content": content,
                },
            )
            inserted += 1

        preprint.local_pdf_path = str(path)
        preprint.indexed_at = now

    return {
        "ok": True,
        "preprint_id": preprint_id,
        "local_pdf_path": str(path),
        "pages": len(reader.pages),
        "chunks_indexed": inserted,
    }


def retrieve_preprint_chunks(
    query: str,
    *,
    arxiv_id: str | None = None,
    top_k: int = 5,
    query_embedding: list[float] | None = None,
) -> list[dict[str, Any]]:
    """Retrieve ranked grounded passages via SQLite FTS5 BM25 (+ optional cosine rerank)."""
    safe_query = sanitize_fts5_query(query)
    if not safe_query:
        return []
    limit = max(1, min(int(top_k), 25))
    fetch_limit = max(limit * 3, 15) if query_embedding else limit

    with session_scope() as session:
        if arxiv_id:
            sql = text(
                "SELECT f.chunk_id, f.preprint_id, f.arxiv_id, f.title, bm25(preprint_chunks_fts) AS rank "
                "FROM preprint_chunks_fts f "
                "WHERE preprint_chunks_fts MATCH :q AND f.arxiv_id = :aid "
                "ORDER BY rank LIMIT :lim"
            )
            rows = session.execute(sql, {"q": safe_query, "aid": arxiv_id.strip(), "lim": fetch_limit}).fetchall()
        else:
            sql = text(
                "SELECT f.chunk_id, f.preprint_id, f.arxiv_id, f.title, bm25(preprint_chunks_fts) AS rank "
                "FROM preprint_chunks_fts f "
                "WHERE preprint_chunks_fts MATCH :q "
                "ORDER BY rank LIMIT :lim"
            )
            rows = session.execute(sql, {"q": safe_query, "lim": fetch_limit}).fetchall()

        if not rows:
            return []

        chunk_ids = [int(r[0]) for r in rows]
        chunk_rows = {
            c.id: c
            for c in session.execute(
                select(PreprintChunk).where(PreprintChunk.id.in_(chunk_ids))
            ).scalars().all()
        }

        results: list[dict[str, Any]] = []
        for r in rows:
            cid, pid, aid, title, bm25_rank = int(r[0]), int(r[1]), str(r[2]), str(r[3]), float(r[4] or 0.0)
            cobj = chunk_rows.get(cid)
            if cobj is None:
                continue
            lexical_score = 1.0 / (1.0 + max(0.0, -bm25_rank)) if bm25_rank < 0 else 0.5
            score = lexical_score
            if query_embedding and isinstance(cobj.embedding_json, list):
                cos = _cosine_similarity(query_embedding, [float(v) for v in cobj.embedding_json])
                score = 0.6 * lexical_score + 0.4 * max(0.0, cos)

            results.append({
                "chunk_id": cid,
                "preprint_id": pid,
                "arxiv_id": aid,
                "title": title,
                "page_number": cobj.page_number,
                "chunk_index": cobj.chunk_index,
                "snippet": cobj.content[:420],
                "content": cobj.content,
                "score": round(score, 4),
            })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]


async def query_preprint_rag(
    query: str,
    *,
    arxiv_id: str | None = None,
    top_k: int = 5,
    router: LLMRouter | None = None,
    query_embedding: list[float] | None = None,
) -> dict[str, Any]:
    """Answer a question strictly grounded in retrieved arXiv PDF chunks.

    Refuses to hallucinate: returns `"No grounded passages found"` when no chunks match.
    """
    passages = retrieve_preprint_chunks(
        query,
        arxiv_id=arxiv_id,
        top_k=top_k,
        query_embedding=query_embedding,
    )
    if not passages:
        return {
            "ok": True,
            "grounded": False,
            "answer": "No grounded passages found",
            "citations": [],
            "model_used": None,
        }

    context_blocks = [
        f"[{idx}] arXiv:{p['arxiv_id']} (p.{p['page_number']}, chunk {p['chunk_index']}) — {p['title']}\n{p['content']}"
        for idx, p in enumerate(passages, start=1)
    ]
    messages = [
        {
            "role": "system",
            "content": (
                "You are a strict research assistant. Answer ONLY using the provided numbered paper passages. "
                "Cite passages inline as [1], [2], etc. If the passages do not contain enough information, "
                "say so clearly without guessing or inventing details."
            ),
        },
        {
            "role": "user",
            "content": f"Question: {query}\n\nPassages:\n\n" + "\n\n---\n\n".join(context_blocks),
        },
    ]

    llm = router or LLMRouter()
    resp = await llm.complete("arxiv_radar", messages, max_tokens=500, temperature=0.2)
    citations = [
        {
            "arxiv_id": p["arxiv_id"],
            "title": p["title"],
            "page_number": p["page_number"],
            "chunk_index": p["chunk_index"],
            "snippet": p["snippet"],
            "score": p["score"],
        }
        for p in passages
    ]
    return {
        "ok": bool(resp.ok),
        "grounded": True,
        "answer": (resp.text or "").strip() or "No grounded passages found",
        "citations": citations,
        "model_used": f"{resp.provider}/{resp.model}" if resp.provider else None,
        "warnings": list(resp.warnings or []),
    }
