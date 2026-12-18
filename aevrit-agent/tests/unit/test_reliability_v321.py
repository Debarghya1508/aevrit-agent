"""Dedicated regression tests for AEVRIT 3.2 / 3.2.1 Cognitive Reliability components."""
from pathlib import Path

from backend.agents.coordinator import benchmark_adaptive_modes, select_execution_mode
from backend.database.models import Opportunity, ProfileFact
from backend.database.session import init_db, session_scope
from backend.knowledge.ingest import add_source
from backend.knowledge import rag as kb_rag
from backend.research.engine import run_deep_research
from backend.tasks import planner


def test_self_healing_rag_acronym_expansion_and_abstention(tmp_path: Path):
    """Self-Healing RAG resolves acronym/terminology queries while abstaining on out-of-domain queries."""
    init_db()
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    (kb_dir / "gpu_mem.md").write_text(
        "Four-bit Q4_K_M quantization fits a 3B large language model in 2.4 GB of GPU video memory.",
        encoding="utf-8",
    )
    add_source(str(kb_dir), label="Test KB", sensitivity="public", auto_index=True)

    ans = kb_rag.grounded_query("LLM VRAM budget", limit=3, synthesize_with_hermes=False)
    assert ans["insufficient_evidence"] is False
    assert ans["abstained"] is False
    assert ans["claim_verification"]["all_citations_valid"] is True

    unans = kb_rag.grounded_query("How do you temper dark couverture chocolate for glossy pralines?", limit=3)
    assert unans["insufficient_evidence"] is True
    assert unans["abstained"] is True
    assert unans["citations"] == []


def test_goal_contract_verifier_and_incomplete_guard():
    """GoalContract marks complete 7-deliverable career missions succeeded and incomplete plans partially_completed."""
    init_db()
    with session_scope() as session:
        if not session.query(ProfileFact).filter_by(category="basic", key="name").first():
            session.add(ProfileFact(category="basic", key="name", value="Candidate", provenance="user_verified", is_verified=True))
        if not session.query(ProfileFact).filter_by(category="skill", key="python").first():
            session.add(ProfileFact(category="skill", key="python", value="Python, ML", provenance="user_verified", is_verified=True))
        if not session.query(Opportunity).filter_by(dedup_key="v321_opp").first():
            session.add(Opportunity(dedup_key="v321_opp", source="synthetic", title="AI Intern", company="Lab", description="Python ML"))

    full_plan = planner.create_plan(
        "Find AI internships, evaluate them, prepare tailored resume and cover letter, "
        "draft follow-ups and calendar reminders, and write final report."
    )
    full_res = planner.execute_plan(full_plan["id"])
    assert full_res["status"] == "succeeded"
    assert full_res["verification"]["verified"] is True
    assert full_res["verification"]["missing_deliverables"] == []

    incomplete_plan = planner.create_plan(
        "Prepare tailored resume and cover letter for AI internships",
        steps=[{"step_key": "only_kb", "title": "Search KB", "assigned_agent": "research", "tool_name": "knowledge_query", "depends_on": []}],
        max_steps=1,
    )
    inc_res = planner.execute_plan(incomplete_plan["id"])
    assert inc_res["status"] == "partially_completed"
    assert len(inc_res["verification"]["missing_deliverables"]) > 0


def test_adaptive_orchestration_mode_selection_and_shared_cache(tmp_path: Path):
    """Adaptive orchestration selects simplest appropriate mode and deduplicates KB lookups via shared cache."""
    init_db()
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    (kb_dir / "quant.md").write_text("4-bit Q4_K_M quantization fits 3B models on 6GB VRAM.", encoding="utf-8")
    add_source(str(kb_dir), label="Synth", sensitivity="public", auto_index=True)

    det_choice = select_execution_mode("Evaluate 4-bit quantization", allow_model=False)
    assert det_choice["mode"] == "deterministic"

    single_choice = select_execution_mode("Search local knowledge for quantization", allow_model=True)
    assert single_choice["mode"] == "single_agent"

    bench = benchmark_adaptive_modes("Evaluate 4-bit quantization using local KB and check automation readiness", use_model=False)
    assert bench["modes"]["sequential_specialists"]["cache_hits"] >= 1
    assert bench["modes"]["deterministic"]["estimated_tokens"] < bench["modes"]["supervisor_multi_agent"]["estimated_tokens"]


def test_deep_research_authority_and_career_doc_guard():
    """Deep Research distinguishes primary papers and refuses to classify tech docs as internship opportunities."""
    init_db()
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        if "fastapi.tiangolo.com" in str(request.url):
            return httpx.Response(200, text="<html><title>FastAPI</title><body>FastAPI framework documentation.</body></html>")
        return httpx.Response(200, text="<html><title>[2005.11401] RAG Paper</title><body>Retrieval-Augmented Generation paper.</body></html>")

    transport = httpx.MockTransport(handler)
    r_car = run_deep_research("Find AI internships", mode="career", urls=["https://fastapi.tiangolo.com/"], authorized=True, transport=transport)
    assert any(row["career_classification"] == "technology_documentation" for row in r_car["comparative_table"])
    assert any("No genuine internship/job opportunity listings found" in g for g in r_car["knowledge_gaps"])

    r_acad = run_deep_research("RAG paper", mode="academic", urls=["https://arxiv.org/abs/2005.11401"], authorized=True, transport=transport)
    assert any(row["authority"] == "primary_paper" and row["publication_date"] == "2020-05" for row in r_acad["comparative_table"])
    assert r_acad["references_verified"] is True
