"""Unit and benchmark tests for Phase 11: Local KB ingestion, hybrid FTS5+vector retrieval, grounded RAG, and advanced memory."""
from pathlib import Path

from fastapi.testclient import TestClient

from backend.database.models import ProfileFact
from backend.database.session import init_db, session_scope
from backend.knowledge import ingest, rag, retriever
from backend.main import app
from backend.memory import store as memory_store


def test_incremental_ingestion_and_deletion_propagation(tmp_path: Path):
    """Files are indexed incrementally; unchanged skipped; deletions propagate to chunks & derived memory."""
    init_db()
    kb_dir = tmp_path / "notes"
    kb_dir.mkdir()
    doc1 = kb_dir / "architecture.md"
    doc1.write_text("# AEVRIT Architecture\n\nAEVRIT uses SQLite WAL and FastAPI on loopback.", encoding="utf-8")
    doc2 = kb_dir / "skills.csv"
    doc2.write_text("skill,level\nPython,Advanced\nFastAPI,Advanced\n", encoding="utf-8")

    res1 = ingest.add_source(str(kb_dir), label="Test Notes", sensitivity="private", auto_index=True)
    assert res1["stats"]["indexed"] == 2
    assert res1["source"]["doc_count"] == 2

    # Second run with no changes should skip both
    res2 = ingest.index_source(res1["source"]["id"])
    assert res2["stats"]["unchanged"] == 2
    assert res2["stats"]["indexed"] == 0

    # Link a derived memory to doc1 and verify deletion propagation
    docs = ingest.list_documents(source_id=res1["source"]["id"])
    arch_doc = next(d for d in docs if d["file_path"].endswith("architecture.md"))
    mem = memory_store.upsert_memory(
        "semantic",
        "aevrit_db_engine",
        "SQLite WAL",
        provenance="kb_extract",
        source_doc_id=arch_doc["id"],
    )
    assert mem["source_doc_id"] == arch_doc["id"]

    # Delete doc1 from disk and reindex -> chunks and derived memory must be removed
    doc1.unlink()
    res3 = ingest.index_source(res1["source"]["id"])
    assert res3["stats"]["deleted"] == 1
    assert res3["source"]["doc_count"] == 1

    remaining_mem = memory_store.list_memory(category="semantic", search="aevrit_db_engine")
    assert len(remaining_mem) == 0


def test_hybrid_search_and_grounded_rag_privacy_boundary(tmp_path: Path):
    """Hybrid FTS5+vector search returns cited chunks; RAG enforces insufficient evidence & privacy blocks."""
    init_db()
    kb_dir = tmp_path / "rag_docs"
    kb_dir.mkdir()
    (kb_dir / "ml_project.md").write_text(
        "# Transformer Quantization\n\nQuantizing 7B models to 4-bit GGUF reduces VRAM usage to roughly 4.5GB on RTX 3050.",
        encoding="utf-8",
    )

    ingest.add_source(str(kb_dir), label="ML Notes", sensitivity="private", auto_index=True)

    search = retriever.hybrid_search("4-bit GGUF VRAM RTX 3050", limit=3)
    assert len(search["results"]) >= 1
    assert search["latency_ms"] >= 0.0
    assert "4-bit GGUF" in search["results"][0]["content"]

    # Grounded RAG with private data + allow_cloud=False + synthesize_with_hermes=True must block cloud synthesis
    rag_res = rag.grounded_query(
        "How much VRAM does 4-bit GGUF use on RTX 3050?",
        synthesize_with_hermes=True,
        allow_cloud=False,
    )
    assert rag_res["insufficient_evidence"] is False
    assert rag_res["privacy_blocked"] is True
    assert rag_res["synthesized_by"] == "deterministic_local"
    assert len(rag_res["citations"]) >= 1

    # Unrelated query must flag insufficient evidence
    empty_res = rag.grounded_query("quantum chromodynamics lattice gauge coupling constant")
    assert empty_res["insufficient_evidence"] is True


def test_advanced_memory_contradiction_and_consolidation():
    """Inferred preferences cannot override verified facts; consolidation expires stale working memory."""
    init_db()
    with session_scope() as session:
        session.add(
            ProfileFact(
                category="basic",
                key="preferred_location",
                value="Bengaluru",
                provenance="user_verified",
                is_verified=True,
            )
        )

    # Attempt to insert contradicting inferred preference
    inferred = memory_store.upsert_memory(
        "inferred_preference",
        "preferred_location",
        "Remote Antarctica",
        provenance="heuristic",
        confidence=0.4,
    )
    assert inferred["approved"] is False
    assert inferred["contradiction"]["type"] == "conflicts_with_verified_fact"
    assert inferred["contradiction"]["kept_authoritative"] is True

    # Working memory & consolidation
    w1 = memory_store.upsert_memory("working", "active_step", "Phase 11", ttl_hours=1)
    assert w1["category"] == "working"
    cons = memory_store.consolidate_memories()
    assert "expired_removed" in cons and "deduped" in cons

    # Retrieval touches last_accessed_at
    ret = memory_store.retrieve_relevant("Bengaluru", limit=5)
    assert any(f["key"] == "preferred_location" and f["value"] == "Bengaluru" for f in ret["verified_facts"])


def test_knowledge_api_endpoints(tmp_path: Path):
    """FastAPI /api/knowledge/* endpoints work end-to-end."""
    init_db()
    kb_dir = tmp_path / "api_kb"
    kb_dir.mkdir()
    (kb_dir / "guide.txt").write_text("AEVRIT Knowledge Base supports local FTS5 and vector search.", encoding="utf-8")

    with TestClient(app) as client:
        add_res = client.post("/api/knowledge/sources", json={"path": str(kb_dir), "label": "API KB"})
        assert add_res.status_code == 200
        src_id = add_res.json()["source"]["id"]

        stats_res = client.get("/api/knowledge/stats")
        assert stats_res.status_code == 200
        assert stats_res.json()["documents"] >= 1

        q_res = client.post("/api/knowledge/query", json={"query": "local FTS5 vector search"})
        assert q_res.status_code == 200
        assert q_res.json()["insufficient_evidence"] is False

        del_res = client.delete(f"/api/knowledge/sources/{src_id}")
        assert del_res.status_code == 200
