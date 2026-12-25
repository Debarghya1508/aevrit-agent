"""Unified async multi-model LLM router with failover, cloud-flag warnings, and SQLite cost logging."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from sqlalchemy import func, select

from backend.core.configuration import get_settings
from backend.database.models import LLMUsageLog
from backend.database.session import session_scope
from backend.llm_router.config import ModelsConfig, ProviderConfig, load_models_config
from backend.llm_router.providers import (
    CloudProcessingDisabledError,
    ProviderError,
    ProviderResponse,
    invoke_provider,
)

logger = logging.getLogger(__name__)

ProviderInvoker = Callable[..., Awaitable[ProviderResponse]]


@dataclass
class LLMResult:
    ok: bool
    text: str = ""
    provider: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    fallback_used: bool = False
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    cloud_blocked: bool = False


class LLMRouter:
    def __init__(
        self,
        config: ModelsConfig | None = None,
        invoker: ProviderInvoker = invoke_provider,
    ) -> None:
        self.config = config or load_models_config()
        self._invoker = invoker

    def _log_usage(
        self,
        *,
        agent_type: str,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        estimated_cost_usd: float,
        latency_ms: float,
        fallback_used: bool,
        success: bool,
        error: str | None = None,
    ) -> None:
        try:
            with session_scope() as session:
                session.add(
                    LLMUsageLog(
                        agent_type=agent_type,
                        provider=provider,
                        model=model,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        estimated_cost_usd=estimated_cost_usd,
                        latency_ms=latency_ms,
                        fallback_used=fallback_used,
                        success=success,
                        error=(error[:500] if error else None),
                    )
                )
        except Exception as exc:
            logger.warning("Failed to persist LLMUsageLog: %s", exc)

    async def complete(
        self,
        agent_type: str,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        response_json: bool = False,
        allow_cloud_override: bool | None = None,
    ) -> LLMResult:
        settings = get_settings()
        cloud_allowed = settings.allow_cloud_processing if allow_cloud_override is None else bool(allow_cloud_override)
        chain = self.config.resolve_chain(agent_type)
        warnings: list[str] = []
        errors: list[str] = []
        cloud_blocked = False

        for idx, provider_id in enumerate(chain):
            cfg: ProviderConfig = self.config.providers[provider_id]
            fallback_used = idx > 0

            if cfg.cloud and not cloud_allowed:
                cloud_blocked = True
                err_msg = str(CloudProcessingDisabledError(provider_id))
                warnings.append(err_msg)
                errors.append(f"{provider_id}: {err_msg}")
                logger.warning("[llm_router] %s (agent_type=%s)", err_msg, agent_type)
                self._log_usage(
                    agent_type=agent_type,
                    provider=provider_id,
                    model=cfg.model,
                    prompt_tokens=0,
                    completion_tokens=0,
                    estimated_cost_usd=0.0,
                    latency_ms=0.0,
                    fallback_used=fallback_used,
                    success=False,
                    error=err_msg,
                )
                continue

            t0 = time.perf_counter()
            try:
                resp = await self._invoker(
                    cfg,
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_json=response_json,
                )
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                cost = self.config.estimate_cost(provider_id, resp.prompt_tokens, resp.completion_tokens)
                self._log_usage(
                    agent_type=agent_type,
                    provider=provider_id,
                    model=resp.model,
                    prompt_tokens=resp.prompt_tokens,
                    completion_tokens=resp.completion_tokens,
                    estimated_cost_usd=cost,
                    latency_ms=latency_ms,
                    fallback_used=fallback_used,
                    success=True,
                )
                return LLMResult(
                    ok=True,
                    text=resp.text,
                    provider=provider_id,
                    model=resp.model,
                    prompt_tokens=resp.prompt_tokens,
                    completion_tokens=resp.completion_tokens,
                    estimated_cost_usd=cost,
                    latency_ms=latency_ms,
                    fallback_used=fallback_used,
                    warnings=warnings,
                    cloud_blocked=cloud_blocked,
                )
            except ProviderError as exc:
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                msg = f"{provider_id}: {exc}"
                errors.append(msg)
                logger.warning("[llm_router] Provider failure (agent_type=%s): %s", agent_type, msg)
                self._log_usage(
                    agent_type=agent_type,
                    provider=provider_id,
                    model=cfg.model,
                    prompt_tokens=0,
                    completion_tokens=0,
                    estimated_cost_usd=0.0,
                    latency_ms=latency_ms,
                    fallback_used=fallback_used,
                    success=False,
                    error=str(exc),
                )
                # Continue to next provider in failover chain
                continue

        return LLMResult(
            ok=False,
            error="All configured LLM providers failed: " + " | ".join(errors),
            warnings=warnings,
            cloud_blocked=cloud_blocked,
        )


def get_usage_summary(limit: int = 50) -> dict[str, Any]:
    """Aggregate token, cost, failover, and recent request telemetry from SQLite."""
    with session_scope() as session:
        totals = session.execute(
            select(
                func.count(LLMUsageLog.id),
                func.coalesce(func.sum(LLMUsageLog.prompt_tokens), 0),
                func.coalesce(func.sum(LLMUsageLog.completion_tokens), 0),
                func.coalesce(func.sum(LLMUsageLog.estimated_cost_usd), 0.0),
            )
        ).one()

        by_provider_rows = session.execute(
            select(
                LLMUsageLog.provider,
                func.count(LLMUsageLog.id),
                func.coalesce(func.sum(LLMUsageLog.prompt_tokens), 0),
                func.coalesce(func.sum(LLMUsageLog.completion_tokens), 0),
                func.coalesce(func.sum(LLMUsageLog.estimated_cost_usd), 0.0),
            ).group_by(LLMUsageLog.provider)
        ).all()

        recent_rows = session.execute(
            select(LLMUsageLog).order_by(LLMUsageLog.id.desc()).limit(limit)
        ).scalars().all()

        return {
            "total_requests": int(totals[0] or 0),
            "total_prompt_tokens": int(totals[1] or 0),
            "total_completion_tokens": int(totals[2] or 0),
            "total_estimated_cost_usd": round(float(totals[3] or 0.0), 6),
            "by_provider": [
                {
                    "provider": r[0],
                    "requests": int(r[1]),
                    "prompt_tokens": int(r[2]),
                    "completion_tokens": int(r[3]),
                    "estimated_cost_usd": round(float(r[4]), 6),
                }
                for r in by_provider_rows
            ],
            "recent": [
                {
                    "id": r.id,
                    "agent_type": r.agent_type,
                    "provider": r.provider,
                    "model": r.model,
                    "prompt_tokens": r.prompt_tokens,
                    "completion_tokens": r.completion_tokens,
                    "estimated_cost_usd": r.estimated_cost_usd,
                    "latency_ms": r.latency_ms,
                    "fallback_used": bool(r.fallback_used),
                    "success": bool(r.success),
                    "error": r.error,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in recent_rows
            ],
        }
