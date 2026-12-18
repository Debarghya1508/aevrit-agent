"""Local document ingestion pipeline with incremental hashing & FTS5+vector indexing."""
import csv
import hashlib
import io
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, text

from backend.database.models import (
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeSource,
    MemoryEntry,
)
from backend.database.session import session_scope
from backend.knowledge.embeddings import TRANSFORMER_MODEL_NAME, embed_batch
from backend.memory.store import sanitize_memory_text

SUPPORTED_EXTENSIONS = {
    ".pdf", ".txt", ".md", ".docx", ".csv",
    ".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".yaml", ".yml", ".sql", ".css", ".html",
}

IGNORED_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".pytest_cache", ".mypy_cache",
}

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB safety cap per file


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_text_from_file(path: Path) -> tuple[str, str]:
    """Extract (title, text) from a supported local file.

    Treats all extracted text strictly as untrusted data.
    """
    ext = path.suffix.lower()
    title = path.name

    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages: list[str] = []
        for idx, page in enumerate(reader.pages):
            txt = (page.extract_text() or "").strip()
            if txt:
                pages.append(f"[Page {idx + 1}]\n{txt}")
        return title, "\n\n".join(pages)

    if ext == ".docx":
        import docx

        doc = docx.Document(str(path))
        paras = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                if cells:
                    paras.append(" | ".join(cells))
        return title, "\n\n".join(paras)

    raw = path.read_text(encoding="utf-8", errors="replace")
    if ext == ".csv":
        buf = io.StringIO(raw)
        rows = [" | ".join(r) for r in csv.reader(buf) if any(cell.strip() for cell in r)]
        return title, "\n".join(rows)

    if ext == ".md":
        for line in raw.splitlines():
            s = line.strip()
            if s.startswith("# "):
                title = s[2:].strip()[:200] or path.name
                break

    return title, raw


def chunk_text(text_body: str, chunk_size: int = 900, overlap: int = 150) -> list[tuple[str | None, str]]:
    """Split text into overlapping chunks with optional section heading."""
    cleaned = sanitize_memory_text(text_body or "").strip()
    if not cleaned:
        return []

    paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    chunks: list[tuple[str | None, str]] = []
    current_heading: str | None = None
    buf: list[str] = []
    buf_len = 0

    def _flush() -> None:
        nonlocal buf, buf_len
        if buf:
            joined = "\n\n".join(buf).strip()
            if joined:
                chunks.append((current_heading, joined))
            # Retain tail for overlap
            tail = joined[-overlap:] if len(joined) > overlap else joined
            buf = [tail] if tail and len(joined) > chunk_size // 2 else []
            buf_len = len(buf[0]) if buf else 0

    for para in paragraphs:
        if para.startswith("#"):
            current_heading = para.lstrip("#").strip()[:200]
        if len(para) > chunk_size:
            _flush()
            start = 0
            while start < len(para):
                piece = para[start : start + chunk_size].strip()
                if piece:
                    chunks.append((current_heading, piece))
                if start + chunk_size >= len(para):
                    break
                start += max(1, chunk_size - overlap)
            continue

        if buf_len + len(para) + 2 > chunk_size and buf:
            _flush()
        buf.append(para)
        buf_len += len(para) + 2

    if buf:
        joined = "\n\n".join(buf).strip()
        if joined and (not chunks or joined != chunks[-1][1]):
            chunks.append((current_heading, joined))

    return chunks


def _serialize_source(s: KnowledgeSource) -> dict[str, Any]:
    return {
        "id": s.id,
        "path": s.path,
        "label": s.label,
        "enabled": bool(s.enabled),
        "sensitivity": s.sensitivity,
        "last_indexed_at": s.last_indexed_at.isoformat() if s.last_indexed_at else None,
        "doc_count": s.doc_count,
        "status": s.status,
        "error": s.error,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def _serialize_doc(d: KnowledgeDocument) -> dict[str, Any]:
    return {
        "id": d.id,
        "source_id": d.source_id,
        "file_path": d.file_path,
        "title": d.title,
        "file_type": d.file_type,
        "content_hash": d.content_hash,
        "mtime": d.mtime,
        "size_bytes": d.size_bytes,
        "sensitivity": d.sensitivity,
        "excluded": bool(d.excluded),
        "chunk_count": d.chunk_count,
        "status": d.status,
        "error": d.error,
        "indexed_at": d.indexed_at.isoformat() if d.indexed_at else None,
    }


def _delete_doc_chunks_and_memories(session, doc_id: int) -> None:
    session.execute(text("DELETE FROM knowledge_chunks_fts WHERE doc_id = :doc_id"), {"doc_id": doc_id})
    session.execute(delete(KnowledgeChunk).where(KnowledgeChunk.doc_id == doc_id))
    # Source deletion propagation to derived memories
    session.execute(delete(MemoryEntry).where(MemoryEntry.source_doc_id == doc_id))


def index_file(
    file_path: Path,
    source_id: int | None = None,
    sensitivity: str = "private",
    embedding_mode: str = "auto",
) -> dict[str, Any]:
    """Incrementally index a single file. Skips if hash & mtime are unchanged."""
    resolved = str(file_path.resolve())
    ext = file_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {ext}")
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(f"File not found: {resolved}")

    stat = file_path.stat()
    if stat.st_size > MAX_FILE_BYTES:
        raise ValueError(f"File exceeds {MAX_FILE_BYTES // (1024 * 1024)}MB cap: {file_path.name}")

    raw_bytes = file_path.read_bytes()
    content_hash = _sha256_bytes(raw_bytes)
    mtime = float(stat.st_mtime)

    with session_scope() as session:
        existing = session.execute(
            select(KnowledgeDocument).where(KnowledgeDocument.file_path == resolved)
        ).scalar_one_or_none()

        if existing and existing.excluded:
            return {"action": "skipped_excluded", "document": _serialize_doc(existing)}

        if existing and existing.content_hash == content_hash and abs(existing.mtime - mtime) < 1e-3 and existing.status == "indexed":
            return {"action": "unchanged", "document": _serialize_doc(existing)}

        try:
            title, extracted = extract_text_from_file(file_path)
            chunks = chunk_text(extracted)
            now = datetime.now(timezone.utc)

            if existing is None:
                doc = KnowledgeDocument(
                    source_id=source_id,
                    file_path=resolved,
                    title=title,
                    file_type=ext.lstrip("."),
                    content_hash=content_hash,
                    mtime=mtime,
                    size_bytes=stat.st_size,
                    sensitivity=sensitivity,
                    excluded=False,
                    chunk_count=len(chunks),
                    status="indexed",
                    indexed_at=now,
                )
                session.add(doc)
                session.flush()
            else:
                _delete_doc_chunks_and_memories(session, existing.id)
                existing.source_id = source_id if source_id is not None else existing.source_id
                existing.title = title
                existing.file_type = ext.lstrip(".")
                existing.content_hash = content_hash
                existing.mtime = mtime
                existing.size_bytes = stat.st_size
                existing.sensitivity = sensitivity
                existing.chunk_count = len(chunks)
                existing.status = "indexed"
                existing.error = None
                existing.indexed_at = now
                doc = existing
                session.flush()

            chunk_texts = [f"{title} {heading or ''} {content}" for heading, content in chunks]
            vecs, emb_model = embed_batch(chunk_texts, mode=embedding_mode)
            for idx, (heading, content) in enumerate(chunks):
                chunk = KnowledgeChunk(
                    doc_id=doc.id,
                    chunk_index=idx,
                    heading=heading,
                    content=content,
                    char_count=len(content),
                    embedding_model=emb_model,
                    vector_json=vecs[idx],
                )
                session.add(chunk)
                session.flush()
                session.execute(
                    text("INSERT INTO knowledge_chunks_fts (chunk_id, doc_id, title, content) VALUES (:cid, :did, :title, :content)"),
                    {"cid": chunk.id, "did": doc.id, "title": title, "content": content},
                )

            return {
                "action": "updated" if existing else "indexed",
                "document": _serialize_doc(doc),
            }
        except Exception as exc:
            if existing is not None:
                existing.status = "error"
                existing.error = str(exc)
                session.flush()
            raise


def add_source(path_str: str, label: str | None = None, sensitivity: str = "private", auto_index: bool = True) -> dict[str, Any]:
    """Authorize a local folder for KB indexing and optionally index it immediately."""
    p = Path(path_str).expanduser().resolve()
    if not p.exists() or not p.is_dir():
        raise ValueError(f"Authorized knowledge folder does not exist or is not a directory: {p}")

    resolved = str(p)
    lbl = (label or p.name or resolved).strip()[:255]

    with session_scope() as session:
        existing = session.execute(select(KnowledgeSource).where(KnowledgeSource.path == resolved)).scalar_one_or_none()
        if existing is None:
            src = KnowledgeSource(path=resolved, label=lbl, enabled=True, sensitivity=sensitivity, status="pending")
            session.add(src)
            session.flush()
        else:
            existing.label = lbl
            existing.enabled = True
            existing.sensitivity = sensitivity
            src = existing
            session.flush()
        src_id = src.id

    if auto_index:
        return index_source(src_id)
    with session_scope() as session:
        src = session.get(KnowledgeSource, src_id)
        return {"source": _serialize_source(src), "stats": {"indexed": 0, "updated": 0, "unchanged": 0, "deleted": 0, "errors": 0}}


def index_source(source_id: int) -> dict[str, Any]:
    """Incrementally scan and index an authorized folder, propagating deletions."""
    with session_scope() as session:
        src = session.get(KnowledgeSource, source_id)
        if src is None:
            raise ValueError("Knowledge source not found")
        if not src.enabled:
            return {"source": _serialize_source(src), "stats": {"skipped": "disabled"}}
        root = Path(src.path)
        sensitivity = src.sensitivity

    if not root.exists() or not root.is_dir():
        with session_scope() as session:
            src = session.get(KnowledgeSource, source_id)
            if src:
                src.status = "missing"
                src.error = f"Folder not found: {root}"
                session.flush()
                return {"source": _serialize_source(src), "stats": {"errors": 1}}

    stats = {"indexed": 0, "updated": 0, "unchanged": 0, "deleted": 0, "errors": 0}
    seen_paths: set[str] = set()

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")]
        for fname in filenames:
            fpath = Path(dirpath) / fname
            if fpath.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            resolved = str(fpath.resolve())
            seen_paths.add(resolved)
            try:
                res = index_file(fpath, source_id=source_id, sensitivity=sensitivity)
                act = res["action"]
                if act in stats:
                    stats[act] += 1
            except Exception:
                stats["errors"] += 1

    # Propagate deletions for files that disappeared from disk
    with session_scope() as session:
        existing_docs = session.execute(
            select(KnowledgeDocument).where(KnowledgeDocument.source_id == source_id)
        ).scalars().all()
        for d in existing_docs:
            if d.file_path not in seen_paths:
                _delete_doc_chunks_and_memories(session, d.id)
                session.delete(d)
                stats["deleted"] += 1

        session.flush()
        remaining = session.execute(
            select(KnowledgeDocument).where(
                KnowledgeDocument.source_id == source_id,
                KnowledgeDocument.excluded == False,  # noqa: E712
            )
        ).scalars().all()
        src = session.get(KnowledgeSource, source_id)
        assert src is not None
        src.doc_count = len(remaining)
        src.last_indexed_at = datetime.now(timezone.utc)
        src.status = "indexed"
        src.error = None
        session.flush()
        serialized = _serialize_source(src)

    return {"source": serialized, "stats": stats}


def list_sources() -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(select(KnowledgeSource).order_by(KnowledgeSource.id.desc())).scalars().all()
        return [_serialize_source(r) for r in rows]


def remove_source(source_id: int) -> bool:
    """Remove an authorized folder and all its indexed documents/chunks/derived memories."""
    with session_scope() as session:
        src = session.get(KnowledgeSource, source_id)
        if src is None:
            return False
        docs = session.execute(select(KnowledgeDocument).where(KnowledgeDocument.source_id == source_id)).scalars().all()
        for d in docs:
            _delete_doc_chunks_and_memories(session, d.id)
            session.delete(d)
        session.delete(src)
        return True


def list_documents(source_id: int | None = None, search: str | None = None, include_excluded: bool = False) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = select(KnowledgeDocument).order_by(KnowledgeDocument.indexed_at.desc(), KnowledgeDocument.id.desc())
        if source_id is not None:
            stmt = stmt.where(KnowledgeDocument.source_id == source_id)
        if not include_excluded:
            stmt = stmt.where(KnowledgeDocument.excluded == False)  # noqa: E712
        rows = session.execute(stmt).scalars().all()
        docs = [_serialize_doc(r) for r in rows]

    if search:
        q = search.strip().lower()
        docs = [d for d in docs if q in d["title"].lower() or q in d["file_path"].lower() or q in d["file_type"].lower()]
    return docs


def delete_document(doc_id: int) -> bool:
    """Delete a document, its FTS5/vector chunks, and propagate deletion to derived memories."""
    with session_scope() as session:
        doc = session.get(KnowledgeDocument, doc_id)
        if doc is None:
            return False
        src_id = doc.source_id
        _delete_doc_chunks_and_memories(session, doc_id)
        session.delete(doc)
        if src_id is not None:
            src = session.get(KnowledgeSource, src_id)
            if src:
                remaining = session.execute(
                    select(KnowledgeDocument).where(
                        KnowledgeDocument.source_id == src_id,
                        KnowledgeDocument.excluded == False,  # noqa: E712
                    )
                ).scalars().all()
                src.doc_count = len(remaining)
        return True


def set_document_excluded(doc_id: int, excluded: bool) -> dict[str, Any] | None:
    """Exclude or re-include a document; excluding purges its chunks & derived memories."""
    with session_scope() as session:
        doc = session.get(KnowledgeDocument, doc_id)
        if doc is None:
            return None
        doc.excluded = bool(excluded)
        if excluded:
            _delete_doc_chunks_and_memories(session, doc_id)
            doc.chunk_count = 0
            doc.status = "excluded"
        else:
            doc.status = "pending"
        session.flush()
        return _serialize_doc(doc)


def get_document_preview(doc_id: int) -> dict[str, Any] | None:
    with session_scope() as session:
        doc = session.get(KnowledgeDocument, doc_id)
        if doc is None:
            return None
        chunks = session.execute(
            select(KnowledgeChunk).where(KnowledgeChunk.doc_id == doc_id).order_by(KnowledgeChunk.chunk_index.asc())
        ).scalars().all()
        return {
            "document": _serialize_doc(doc),
            "chunks": [
                {
                    "id": c.id,
                    "chunk_index": c.chunk_index,
                    "heading": c.heading,
                    "content": c.content,
                    "char_count": c.char_count,
                }
                for c in chunks
            ],
        }


def knowledge_stats() -> dict[str, Any]:
    with session_scope() as session:
        sources = session.execute(select(KnowledgeSource)).scalars().all()
        docs = session.execute(select(KnowledgeDocument).where(KnowledgeDocument.excluded == False)).scalars().all()  # noqa: E712
        chunks_count = session.execute(text("SELECT COUNT(*) FROM knowledge_chunks")).scalar() or 0
        fts_count = session.execute(text("SELECT COUNT(*) FROM knowledge_chunks_fts")).scalar() or 0
        return {
            "sources": len(sources),
            "documents": len(docs),
            "chunks": int(chunks_count),
            "fts_entries": int(fts_count),
            "retrieval_mode": "hybrid_fts5_bge_small_rrf",
            "embedding_model": TRANSFORMER_MODEL_NAME,
            "embedding_dim": 384,
        }


def migrate_legacy_embeddings() -> dict[str, int]:
    """Non-destructively upgrade legacy hashed-subword-128d chunks to BGE-small-en-v1.5."""
    with session_scope() as session:
        legacy = session.execute(
            select(KnowledgeChunk).where(KnowledgeChunk.embedding_model != TRANSFORMER_MODEL_NAME)
        ).scalars().all()
        if not legacy:
            return {"upgraded": 0}
        texts = [f"{c.heading or ''} {c.content}" for c in legacy]
        vecs, model_name = embed_batch(texts, mode="auto")
        for c, v in zip(legacy, vecs):
            c.vector_json = v
            c.embedding_model = model_name
        return {"upgraded": len(legacy)}
