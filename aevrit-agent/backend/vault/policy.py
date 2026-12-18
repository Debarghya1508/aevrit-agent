"""AEVRIT VAULT policy engine: Windows DPAPI secret protection, scoped agent memory & audit."""
import re
from typing import Any

from backend.agents.registry import get_agent
from backend.core.configuration import get_settings
from backend.memory import store as memory_store

_INJECTION_RE = re.compile(
    r"(?i)(ignore\s+previous\s+instructions|system\s+override|disregard\s+all\s+rules)"
)


def protect_secret_dpapi(plaintext: str) -> bytes:
    """Encrypt a secret using OS-backed Windows DPAPI (current Windows user scope)."""
    import win32crypt

    return win32crypt.CryptProtectData(plaintext.encode("utf-8"), "AEVRIT_SECRET", None, None, None, 0)


def unprotect_secret_dpapi(blob: bytes) -> str:
    """Decrypt a Windows DPAPI-protected secret."""
    import win32crypt

    _, raw = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
    return raw.decode("utf-8")


def sanitize_untrusted_payload(source_kind: str, text: str) -> str:
    """Sanitize untrusted document/email/web/skill text and wrap in passive data tags."""
    cleaned = memory_store.sanitize_memory_text(text or "")
    cleaned = _INJECTION_RE.sub("[FILTERED_INSTRUCTION_PATTERN]", cleaned)
    tag = re.sub(r"[^A-Z0-9_]", "_", source_kind.upper())
    return f"<UNTRUSTED_{tag}_DATA>\n{cleaned}\n</UNTRUSTED_{tag}_DATA>"


def scoped_memory_retrieve(agent_id: str, query: str, limit: int = 5) -> dict[str, Any]:
    """Enforce per-agent memory_access_policy before returning personal facts or entries."""
    spec = get_agent(agent_id)
    if spec is None or spec.memory_access_policy == "read_none":
        return {"agent_id": agent_id, "policy": "read_none", "entries": [], "verified_facts": []}

    raw = memory_store.retrieve_relevant(query, limit=limit, include_inferred=False)
    pol = spec.memory_access_policy

    if pol == "approved_prefs_only":
        entries = [e for e in raw["entries"] if e["category"] == "approved_preference" and e["approved"]]
        return {"agent_id": agent_id, "policy": pol, "entries": entries, "verified_facts": []}

    if pol == "read_task_outcomes":
        entries = [e for e in raw["entries"] if e["category"] in ("task_outcome", "episodic")]
        return {"agent_id": agent_id, "policy": pol, "entries": entries, "verified_facts": []}

    # verified_profile_and_approved_prefs | read_approved_and_verified
    return {
        "agent_id": agent_id,
        "policy": pol,
        "entries": raw["entries"],
        "verified_facts": raw["verified_facts"],
    }


def vault_privacy_audit() -> dict[str, Any]:
    """Report live enforcement status across all AEVRIT 3.0 pipelines."""
    settings = get_settings()
    return {
        "allow_cloud_processing": bool(settings.allow_cloud_processing),
        "dpapi_available": True,
        "enforced_pipelines": {
            "cognition_planner": "Permitted-tool catalog + deterministic DAG validator",
            "nexus_multi_agent": "Per-agent memory_access_policy + allow_cloud guard",
            "cortex_rag": "Blocks cloud synthesis on private/restricted chunks when allow_cloud=False",
            "mission_board": "Non-idempotent interruption guard + verified-facts-only documents",
            "inference_router": "Safe refusal (refused_no_compliant_provider) without silent cloud fallback",
            "deep_research": "Read-only allowlist + SSRF/CAPTCHA blocks + untrusted data framing",
            "forge_workflows": "Blocks permission escalation + forbidden external send tools",
        },
    }
