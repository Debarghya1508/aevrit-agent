"""AEVRIT CORTEX Retriever: SQLite FTS5 BM25 + BGE-small-en-v1.5 semantic + RRF + reranking."""
import re
import time
from typing import Any

from sqlalchemy import bindparam, select, text

from backend.database.models import KnowledgeChunk, KnowledgeDocument
from backend.database.session import session_scope
from backend.knowledge.embeddings import (
    HASHED_MODEL_NAME,
    TRANSFORMER_MODEL_NAME,
    cosine_similarity,
    embed_hashed,
    embed_text_with_model,
)

_FTS_TERM_RE = re.compile(r"[A-Za-z0-9_]+")


def _build_fts_query(query: str, or_mode: bool = False) -> str:
    terms = [t for t in _FTS_TERM_RE.findall(query or "") if len(t) >= 2]
    if not terms:
        return ""
    quoted = [f'"{t}"*' for t in terms[:10]]
    joiner = " OR " if or_mode else " AND "
    return joiner.join(quoted)


def _rerank_score(query: str, base_score: float, vec_sim: float, title: str, heading: str | None, content: str) -> float:
    """Deterministic multi-signal reranker combining phrase match, token coverage, and semantic sim."""
    q_low = (query or "").lower().strip()
    q_terms = {t for t in _FTS_TERM_RE.findall(q_low) if len(t) >= 2}
    hay = f"{title} {heading or ''} {content}".lower()
    term_hits = sum(1 for t in q_terms if t in hay) / max(1, len(q_terms))
    phrase_bonus = 0.03 if q_low and q_low in hay else 0.0
    heading_bonus = 0.015 if heading and any(t in heading.lower() for t in q_terms) else 0.0
    return base_score + (vec_sim * 0.04) + (term_hits * 0.025) + phrase_bonus + heading_bonus


def hybrid_search(
    query: str,
    limit: int = 6,
    file_type: str | None = None,
    source_id: int | None = None,
    sensitivity: str | None = None,
    or_mode: bool = False,
    retrieval_mode: str = "hybrid_rerank",  # lexical | hashed | semantic | hybrid | hybrid_rerank
    allowed_sensitivities: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Execute configurable retrieval across lexical FTS5, hashed, BGE-small semantic, or hybrid+rerank."""
    t0 = time.perf_counter()
    clean_q = (query or "").strip()
    if not clean_q:
        return {"query": query, "results": [], "latency_ms": 0.0, "mode": retrieval_mode}

    q_hashed = embed_hashed(clean_q)
    q_sem: list[float] | None = None
    sem_model = HASHED_MODEL_NAME
    if retrieval_mode in ("semantic", "hybrid", "hybrid_rerank"):
        q_sem, sem_model = embed_text_with_model(clean_q, mode="auto")

    fts_expr = _build_fts_query(clean_q, or_mode=or_mode)

    with session_scope() as session:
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
        if allowed_sensitivities is not None:
            doc_stmt = doc_stmt.where(KnowledgeDocument.sensitivity.in_(allowed_sensitivities))

        docs = session.execute(doc_stmt).scalars().all()
        doc_map = {d.id: d for d in docs}
        if not doc_map:
            return {
                "query": query,
                "results": [],
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "mode": retrieval_mode,
            }

        # 1. Lexical ranking via SQLite FTS5 BM25
        fts_ranks: dict[int, int] = {}
        if retrieval_mode in ("lexical", "hybrid", "hybrid_rerank") and fts_expr:
            try:
                if allowed_sensitivities is None:
                    statement = text(
                        "SELECT chunk_id, bm25(knowledge_chunks_fts) AS rank_score "
                        "FROM knowledge_chunks_fts WHERE knowledge_chunks_fts MATCH :q "
                        "ORDER BY rank_score ASC LIMIT 60"
                    )
                    parameters = {"q": fts_expr}
                else:
                    statement = text(
                        "SELECT knowledge_chunks_fts.chunk_id, bm25(knowledge_chunks_fts) AS rank_score "
                        "FROM knowledge_chunks_fts "
                        "JOIN knowledge_chunks kc ON kc.id = CAST(knowledge_chunks_fts.chunk_id AS INTEGER) "
                        "JOIN knowledge_documents kd ON kd.id = kc.doc_id "
                        "WHERE knowledge_chunks_fts MATCH :q AND kd.sensitivity IN :allowed "
                        "AND kd.excluded = 0 AND kd.status = 'indexed' "
                        "ORDER BY rank_score ASC LIMIT 60"
                    ).bindparams(bindparam("allowed", expanding=True))
                    parameters = {"q": fts_expr, "allowed": allowed_sensitivities}
                rows = session.execute(statement, parameters).fetchall()
                for rank_pos, r in enumerate(rows, start=1):
                    fts_ranks[int(r[0])] = rank_pos
            except Exception:
                fts_ranks = {}

        # 2. Vector similarity ranking over eligible chunks
        chunks = session.execute(
            select(KnowledgeChunk).where(KnowledgeChunk.doc_id.in_(list(doc_map.keys())))
        ).scalars().all()

        chunk_map = {c.id: c for c in chunks}
        vec_scored: list[tuple[int, float]] = []
        vec_sims: dict[int, float] = {}

        if retrieval_mode in ("hashed", "semantic", "hybrid", "hybrid_rerank"):
            for ch in chunks:
                if retrieval_mode == "hashed":
                    qv = q_hashed
                    cv = ch.vector_json if (ch.vector_json and len(ch.vector_json) == len(q_hashed)) else embed_hashed(ch.content)
                    sim = cosine_similarity(qv, cv)
                else:
                    if q_sem is not None and ch.vector_json and len(ch.vector_json) == len(q_sem):
                        sim = cosine_similarity(q_sem, ch.vector_json)
                    else:
                        # Graceful fallback for legacy 128-dim chunks
                        sim = cosine_similarity(q_hashed, ch.vector_json)
                vec_sims[ch.id] = sim
                vec_scored.append((ch.id, sim))
            vec_scored.sort(key=lambda item: item[1], reverse=True)

        min_sim = 0.52 if sem_model == TRANSFORMER_MODEL_NAME and retrieval_mode != "hashed" else 0.08
        vec_ranks: dict[int, int] = {}
        for idx, (cid, sim) in enumerate(vec_scored, start=1):
            if sim >= min_sim:
                vec_ranks[cid] = idx

        # 3. Fusion / Scoring
        k = 60.0
        candidate_ids = set(fts_ranks.keys()) | set(vec_ranks.keys())
        scored: list[tuple[float, int]] = []
        for cid in candidate_ids:
            if cid not in chunk_map:
                continue
            ch = chunk_map[cid]
            doc = doc_map[ch.doc_id]
            base = 0.0
            if cid in fts_ranks:
                base += 1.2 / (k + fts_ranks[cid])
            if cid in vec_ranks:
                base += 1.1 / (k + vec_ranks[cid])
            sim = vec_sims.get(cid, 0.0)
            if retrieval_mode == "hybrid_rerank":
                final = _rerank_score(clean_q, base, sim, doc.title, ch.heading, ch.content)
            else:
                final = base + max(0.0, sim) * 0.02
            scored.append((final, cid))

        scored.sort(key=lambda pair: pair[0], reverse=True)

        results: list[dict[str, Any]] = []
        for score, cid in scored[:limit]:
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
                "embedding_model": getattr(ch, "embedding_model", HASHED_MODEL_NAME),
                "score": round(score, 5),
                "vector_sim": round(vec_sims.get(cid, 0.0), 4),
                "fts_rank": fts_ranks.get(cid),
                "vec_rank": vec_ranks.get(cid),
            })

    return {
        "query": query,
        "results": results,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "mode": retrieval_mode,
        "embedding_model": sem_model,
    }
