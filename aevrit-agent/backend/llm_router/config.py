"""Pydantic v2 config loader for config/models.yaml."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from backend.core.configuration import get_settings


class ProviderConfig(BaseModel):
    kind: Literal["local_ollama", "google_genai", "openai"]
    model: str
    base_url: str | None = None
    api_key_env: str | None = None
    timeout_seconds: float = 45.0
    max_retries: int = 1
    cost_per_1k_prompt_usd: float = 0.0
    cost_per_1k_completion_usd: float = 0.0
    cloud: bool = False


class AgentRouteConfig(BaseModel):
    primary: str
    fallbacks: list[str] = Field(default_factory=list)
    purpose: str = ""


class ModelsConfig(BaseModel):
    version: int = 1
    default_provider: str = "hermes_ollama"
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    agent_routes: dict[str, AgentRouteConfig] = Field(default_factory=dict)

    def resolve_chain(self, agent_type: str) -> list[str]:
        route = self.agent_routes.get(agent_type) or self.agent_routes.get("default")
        if route is None:
            return [self.default_provider]
        chain = [route.primary, *route.fallbacks]
        # Preserve order while deduplicating
        seen: set[str] = set()
        return [p for p in chain if p in self.providers and not (p in seen or seen.add(p))]

    def estimate_cost(self, provider_id: str, prompt_tokens: int, completion_tokens: int) -> float:
        cfg = self.providers.get(provider_id)
        if cfg is None:
            return 0.0
        cost = (
            (max(0, prompt_tokens) / 1000.0) * cfg.cost_per_1k_prompt_usd
            + (max(0, completion_tokens) / 1000.0) * cfg.cost_per_1k_completion_usd
        )
        return round(cost, 8)


def load_models_config(path: Path | None = None) -> ModelsConfig:
    cfg_path = path or get_settings().models_config_file
    if not cfg_path.exists():
        # Safe minimal default if config/models.yaml is absent (local-only Ollama)
        return ModelsConfig(
            providers={
                "hermes_ollama": ProviderConfig(
                    kind="local_ollama",
                    base_url="http://127.0.0.1:11434",
                    model="hermes-3-llama-3.1-8b",
                    cloud=False,
                )
            },
            agent_routes={"default": AgentRouteConfig(primary="hermes_ollama")},
        )
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    return ModelsConfig.model_validate(raw)
