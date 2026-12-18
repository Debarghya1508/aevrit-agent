"""Hybrid local retrieval: SQLite FTS5 BM25 + dense vector cosine similarity + RRF fusion."""
import re
import time
from typing import Any

from sqlalchemy import select, text

from backend.database.models import KnowledgeChunk, KnowledgeDocument
from backend.database.session import session_scope
from backend.knowledge.embeddings import cosine_similarity, embed_text

_FTS_TERM_RE = re.compile(r"[A-Za-z0-9_]+")


def _build_fts_query(query: str, or_mode: bool = False) -> str:
    terms = [t for t in _FTS_TERM_RE.findall(query or "") if len(t) >= 2]
    if not terms:
        return ""
    # Prefix-wildcard each term slightly for stem/partial resilience
    quoted = [f'"{t}"*' for t in terms[:10]]
    joiner = " OR " if or_mode else " AND "
    return joiner.join(quoted)


def hybrid_search(
    query: str,
    limit: int = 6,
    file_type: str | None = None,
    source_id: int | None = None,
    sensitivity: str | None = None,
    or_mode: bool = False,
) -> dict[str, Any]:
    """Execute hybrid lexical (FTS5 BM25) + semantic vector retrieval with RRF fusion."""
    t0 = time.perf_counter()
    clean_q = (query or "").strip()
    if not clean_q:
        return {"query": query, "results": [], "latency_ms": 0.0, "mode": "hybrid_fts5_vector_rrf"}

    q_vec = embed_text(clean_q)
    fts_expr = _build_fts_query(clean_q, or_mode=or_mode)

    with session_scope() as session:
        # Build metadata filter map of eligible documents
        doc_stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.excluded == False,  # noqa: E712
            KnowledgeDocument.status == "indexed",
        )
        if file_type:
            doc_stmt = doc_stmt.where(KnowledgeDocument.file_type == file_type.lower().lstrip("."))
        if source_id is not None:
            doc_stmt = doc_stmt.where(KnowledgeDocument.source_id == source_id)
        if sensitivity:
            doc_stmt = doc_stmt.where(KnowledgeDocument.sensitivity == sensitivity)

        docs = session.execute(doc_stmt).scalars().all()
        doc_map = {d.id: d for d in docs}
        if not doc_map:
            return {
                "query": query,
                "results": [],
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "mode": "hybrid_fts5_vector_rrf",
            }

        # 1. Lexical ranking via SQLite FTS5 BM25
        fts_ranks: dict[int, int] = {}
        if fts_expr:
            try:
                rows = session.execute(
                    text(
                        "SELECT chunk_id, bm25(knowledge_chunks_fts) AS rank_score "
                        "FROM knowledge_chunks_fts "
                        "WHERE knowledge_chunks_fts MATCH :q "
                        "ORDER BY rank_score ASC LIMIT 40"
                    ),
                    {"q": fts_expr},
                ).fetchall()
                rank_pos = 1
                for r in rows:
                    cid = int(r[0])
                    fts_ranks[cid] = rank_pos
                    rank_pos += 1
            except Exception:
                fts_ranks = {}

        # 2. Vector similarity ranking over eligible chunks
        chunks = session.execute(
            select(KnowledgeChunk).where(KnowledgeChunk.doc_id.in_(list(doc_map.keys())))
        ).scalars().all()

        vec_scored: list[tuple[int, float, KnowledgeChunk]] = []
        for ch in chunks:
            sim = cosine_similarity(q_vec, ch.vector_json)
            vec_scored.append((ch.id, sim, ch))
        vec_scored.sort(key=lambda item: item[1], reverse=True)

        vec_ranks: dict[int, int] = {}
        vec_sims: dict[int, float] = {}
        chunk_map: dict[int, KnowledgeChunk] = {}
        for idx, (cid, sim, ch) in enumerate(vec_scored, start=1):
            chunk_map[cid] = ch
            vec_sims[cid] = sim
            if sim > 0.05:
                vec_ranks[cid] = idx

        # 3. Reciprocal Rank Fusion (k = 60)
        k = 60.0
        candidate_ids = set(fts_ranks.keys()) | set(vec_ranks.keys())
        fused: list[tuple[float, int]] = []
        for cid in candidate_ids:
            if cid not in chunk_map:
                continue
            score = 0.0
            if cid in fts_ranks:
                score += 1.2 / (k + fts_ranks[cid])
            if cid in vec_ranks:
                score += 1.0 / (k + vec_ranks[cid])
            # Small bonus for high direct cosine similarity
            score += max(0.0, vec_sims.get(cid, 0.0)) * 0.02
            fused.append((score, cid))

        fused.sort(key=lambda pair: pair[0], reverse=True)

        results: list[dict[str, Any]] = []
        for score, cid in fused[:limit]:
            ch = chunk_map[cid]
            doc = doc_map[ch.doc_id]
            results.append({
                "chunk_id": ch.id,
                "doc_id": doc.id,
                "title": doc.title,
                "file_path": doc.file_path,
                "file_type": doc.file_type,
                "sensitivity": doc.sensitivity,
                "chunk_index": ch.chunk_index,
                "heading": ch.heading,
                "content": ch.content,
                "score": round(score, 5),
                "vector_sim": round(vec_sims.get(cid, 0.0), 4),
                "fts_rank": fts_ranks.get(cid),
                "vec_rank": vec_ranks.get(cid),
            })

    return {
        "query": query,
        "results": results,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "mode": "hybrid_fts5_vector_rrf",
    }
