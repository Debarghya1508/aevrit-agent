"""Unit tests for Phase 26: AEVRIT DEEP RESEARCH multi-mode grounded reports & export."""
from pathlib import Path
import httpx
from fastapi.testclient import TestClient

from backend.database.session import init_db
from backend.knowledge import ingest
from backend.main import app
from backend.research import engine


def test_deep_research_modes_grounding_and_exports(tmp_path: Path):
    """Deep Research grounds findings in KB + authorized web sources, flags gaps, and exports MD/DOCX."""
    init_db()
    kb = tmp_path / "dr_kb"
    kb.mkdir()
    (kb / "quant_notes.md").write_text(
        "# Quantization Tradeoffs\n\n4-bit AWQ retains accuracy while keeping 7B models under 5GB VRAM.",
        encoding="utf-8",
    )
    src = ingest.add_source(str(kb), label="DRBench", sensitivity="public", auto_index=True)

    def _mock_web(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><head><title>Ollama Docs</title></head><body><p>Supports Q4_K_M quantization.</p></body></html>",
        )

    rep = engine.run_deep_research(
        "Compare local quantization tradeoffs for 6GB VRAM",
        mode="comparative",
        urls=["https://example.com/quant"],
        authorized=True,
        transport=httpx.MockTransport(_mock_web),
    )
    assert rep["mode"] == "comparative"
    assert rep["references_verified"] is True
    assert len(rep["source_references"]) >= 2
    assert any("[Source 1]" in f for f in rep["key_findings"])

    # Export Markdown & DOCX
    mt_md, md_body = engine.export_report(rep["id"], fmt="md")
    assert mt_md == "text/markdown"
    assert "# Deep Research Report (Comparative)" in md_body

    mt_docx, docx_path = engine.export_report(rep["id"], fmt="docx")
    assert "wordprocessingml" in mt_docx
    assert Path(docx_path).exists()

    ingest.remove_source(src["source"]["id"])


def test_deep_research_api_endpoints():
    init_db()
    with TestClient(app) as client:
        r = client.post("/api/research/run", json={"objective": "Unmatched obscure topic xyz999", "mode": "quick"})
        assert r.status_code == 200
        data = r.json()
        assert len(data["knowledge_gaps"]) >= 1

        exp = client.get(f"/api/research/reports/{data['id']}/export?fmt=md")
        assert exp.status_code == 200
        assert "Executive Summary" in exp.text
