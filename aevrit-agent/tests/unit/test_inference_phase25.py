"""Unit tests for Phase 25: AEVRIT INFERENCE capability registry, tool/context filtering & benchmarker."""
import json
import httpx
from fastapi.testclient import TestClient

from backend.database.session import init_db
from backend.main import app
from backend.routing import capabilities, router as model_router


def test_capability_filtering_tools_context_and_vram():
    """Router excludes local models lacking tool support, context capacity, or RTX 3050 VRAM fit."""
    init_db()
    phi3 = [{"name": "phi3:mini-4k-instruct-q4", "size_gb": 2.6, "fits_rtx3050_6gb": True}]

    # phi3 lacks tool support -> private tool task must safely refuse rather than leak to cloud
    r_no_tools = model_router.route_task(
        "private_tool_task",
        complexity="lightweight",
        sensitivity="private",
        requires_tools=True,
        allow_cloud_override=False,
        local_models_override=phi3,
    )
    assert r_no_tools["allowed"] is False
    assert r_no_tools["decision"] == "refused_no_compliant_provider"

    # phi3 has 4096 token context -> 25,000 chars (~6250 tokens) exceeds it -> safe refusal
    r_ctx = model_router.route_task(
        "large_private_doc",
        complexity="lightweight",
        sensitivity="private",
        context_chars=25000,
        allow_cloud_override=False,
        local_models_override=phi3,
    )
    assert r_ctx["allowed"] is False
    assert r_ctx["decision"] == "refused_no_compliant_provider"

    # qwen2.5:3b supports tools, 32k context, and fits 6GB VRAM -> selected!
    qwen = [{"name": "qwen2.5:3b-instruct-q4_K_M", "size_gb": 2.4, "fits_rtx3050_6gb": True}]
    r_ok = model_router.route_task(
        "private_tool_task",
        complexity="lightweight",
        sensitivity="private",
        requires_tools=True,
        context_chars=25000,
        allow_cloud_override=False,
        local_models_override=qwen,
    )
    assert r_ok["allowed"] is True
    assert r_ok["decision"] == "local_ollama"
    assert r_ok["model"] == "qwen2.5:3b-instruct-q4_K_M"


def test_local_model_benchmarker_and_capabilities_api():
    def _mock_ollama(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"response": '{"status": "ok", "sum": 4}', "eval_count": 20, "eval_duration": 500_000_000},
        )

    b = capabilities.benchmark_local_model(
        "qwen2.5:3b-instruct-q4_K_M",
        transport=httpx.MockTransport(_mock_ollama),
    )
    assert b["available"] is True
    assert b["tokens_per_sec"] == 40.0
    assert b["structured_json_ok"] is True

    with TestClient(app) as client:
        caps_res = client.get("/api/routing/capabilities")
        assert caps_res.status_code == 200
        assert "qwen2.5:3b-instruct-q4_K_M" in caps_res.json()["registry"]
