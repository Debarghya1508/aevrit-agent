"""Unit tests for Phase 17: Deterministic, local/private, authorized cloud, and safe refusal routing."""
from fastapi.testclient import TestClient

from backend.database.session import init_db
from backend.main import app
from backend.routing import router as model_router


def test_four_routing_outcomes_and_vram_guard():
    """Verify deterministic, local/private, safe-refusal, and authorized-cloud routing."""
    init_db()

    # 1. Deterministic routing
    r_det = model_router.route_task("count_deadlines", complexity="deterministic", sensitivity="restricted")
    assert r_det["allowed"] is True
    assert r_det["decision"] == "deterministic"
    assert r_det["provider"] == "deterministic_code"

    # 2. Local/private routing (qualified <= 5GB model)
    r_loc = model_router.route_task(
        "summarize_private_email",
        complexity="lightweight",
        sensitivity="private",
        allow_cloud_override=False,
        local_models_override=[{"name": "qwen2.5:3b-instruct-q4_K_M", "size_gb": 2.1, "fits_rtx3050_6gb": True}],
    )
    assert r_loc["allowed"] is True
    assert r_loc["decision"] == "local_ollama"
    assert r_loc["provider"] == "ollama"

    # 3. Safe refusal when private + no qualified local model + cloud disabled
    r_ref = model_router.route_task(
        "extract_resume_pii",
        complexity="complex_reasoning",
        sensitivity="restricted",
        allow_cloud_override=False,
        local_models_override=[{"name": "llama3:70b", "size_gb": 40.0, "fits_rtx3050_6gb": False}],
    )
    assert r_ref["allowed"] is False
    assert r_ref["decision"] == "refused_no_compliant_provider"
    assert r_ref["provider"] == "none"

    # 4. Authorized cloud routing for public data
    r_cld = model_router.route_task(
        "public_research_synthesis",
        complexity="complex_reasoning",
        sensitivity="public",
        allow_cloud_override=True,
        local_models_override=[],
    )
    assert r_cld["allowed"] is True
    assert r_cld["decision"] == "authorized_cloud"
    assert r_cld["provider"] == "gemini"


def test_routing_api_endpoints():
    """FastAPI /api/routing/* endpoints return provider status, decisions, and logs."""
    init_db()
    with TestClient(app) as client:
        p = client.get("/api/routing/providers")
        assert p.status_code == 200
        assert p.json()["hardware"]["vram_gb"] == 6.0

        ev = client.post(
            "/api/routing/evaluate",
            json={"task_label": "api_det_test", "complexity": "deterministic", "sensitivity": "private"},
        )
        assert ev.status_code == 200
        assert ev.json()["decision"] == "deterministic"

        logs = client.get("/api/routing/logs")
        assert logs.status_code == 200
        assert any(l["task_label"] == "api_det_test" for l in logs.json()["logs"])
