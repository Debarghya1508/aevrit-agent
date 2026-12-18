"""Phase 23 AEVRIT CORTEX evaluation: 5-mode comparison (lexical, hashed, semantic, hybrid, hybrid_rerank)."""
import math
from pathlib import Path

from backend.database.models import KnowledgeChunk
from backend.database.session import init_db, session_scope
from backend.knowledge import embeddings, ingest, rag, retriever


def _eval_mode(mode: str, eval_cases: list[tuple[str, str]]) -> dict[str, float]:
    k = 3
    hits = 0
    mrr_sum = 0.0
    ndcg_sum = 0.0
    latencies = []

    for q, expected_stem in eval_cases:
        res = retriever.hybrid_search(q, limit=k, retrieval_mode=mode)
        latencies.append(res["latency_ms"])
        ranked_files = [Path(r["file_path"]).name for r in res["results"]]
        if any(expected_stem in fn for fn in ranked_files):
            hits += 1
        for idx, fn in enumerate(ranked_files, start=1):
            if expected_stem in fn:
                mrr_sum += 1.0 / idx
                ndcg_sum += 1.0 / math.log2(idx + 1)
                break

    n = len(eval_cases)
    return {
        "recall_at_3": round(hits / n, 4),
        "mrr": round(mrr_sum / n, 4),
        "ndcg_at_3": round(ndcg_sum / n, 4),
        "avg_ms": round(sum(latencies) / n, 2),
    }


def test_cortex_five_mode_rag_evaluation(tmp_path: Path):
    """Evaluate lexical, hashed, semantic, hybrid, and hybrid_rerank on synonyms, paraphrases, distractors & unanswerables."""
    init_db()
    kb = tmp_path / "cortex_eval"
    kb.mkdir()

    docs = {
        "telecommuting_policy.md": "# Workplace Policy\n\nEmployees may request a flexible telecommuting arrangement up to three days per week.",
        "vehicle_expense.md": "# Fleet Maintenance\n\nAnnual automobile repair and servicing receipts must be submitted to finance.",
        "gpu_quantization.md": "# Edge Inference\n\n4-bit GGUF quantization fits 7B models inside 6GB RTX 3050 VRAM.",
        "oauth_security.md": "# Desktop Auth\n\nDesktop OAuth 2.0 uses PKCE S256 challenges and loopback listeners.",
        "distractor_weather.md": "# Weather Almanac\n\nMonsoon rainfall averages peak in July across coastal regions.",
        "distractor_cooking.md": "# Kitchen Notes\n\nSourdough fermentation requires 12 hours at cool room temperature.",
    }
    for fname, body in docs.items():
        (kb / fname).write_text(body, encoding="utf-8")

    src = ingest.add_source(str(kb), label="CortexEval", sensitivity="public", auto_index=True)
    assert src["stats"]["indexed"] == 6

    eval_cases = [
        # Exact keyword
        ("4-bit GGUF RTX 3050 VRAM", "gpu_quantization.md"),
        # True synonym (no shared words!)
        ("remote work flexibility", "telecommuting_policy.md"),
        # Semantic paraphrase
        ("car servicing reimbursement bills", "vehicle_expense.md"),
        # Technical paraphrase
        ("local desktop login token verification", "oauth_security.md"),
    ]

    scores = {
        m: _eval_mode(m, eval_cases)
        for m in ("lexical", "hashed", "semantic", "hybrid", "hybrid_rerank")
    }
    print("\nCORTEX 5-mode eval:", scores)

    # Semantic & hybrid_rerank must outperform lexical/hashed on synonym + paraphrase recall
    assert scores["semantic"]["recall_at_3"] >= 0.75
    assert scores["hybrid_rerank"]["recall_at_3"] >= scores["lexical"]["recall_at_3"]
    assert scores["hybrid_rerank"]["recall_at_3"] >= scores["hashed"]["recall_at_3"]

    # Unanswerable query must trigger insufficient_evidence=True
    unans = rag.grounded_query("quantum chromodynamics lattice gauge coupling constant")
    assert unans["insufficient_evidence"] is True

    # Non-destructive migration check: mark one chunk legacy & migrate it back
    with session_scope() as session:
        ch = session.query(KnowledgeChunk).first()
        assert ch is not None
        ch.embedding_model = embeddings.HASHED_MODEL_NAME
        ch.vector_json = embeddings.embed_hashed(ch.content)

    mig = ingest.migrate_legacy_embeddings()
    assert mig["upgraded"] >= 1

    ingest.remove_source(src["source"]["id"])
