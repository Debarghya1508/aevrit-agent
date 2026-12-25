"""Relevance ranker and 5-bullet Morning Research Briefing generator."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select

from backend.agents.job_hunter.profile_loader import load_user_profile
from backend.core.runtime_config import get_runtime_config
from backend.database.models import ArxivPreprint, ResearchBriefing
from backend.database.session import session_scope
from backend.llm_router import LLMRouter

logger = logging.getLogger(__name__)


def _extract_json_object(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if raw.startswith("{") and raw.endswith("}"):
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(1))
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    m2 = re.search(r"(\{.*\})", raw, flags=re.DOTALL)
    if m2:
        try:
            obj = json.loads(m2.group(1))
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    return None


def _profile_summary_text(profile: dict[str, Any]) -> str:
    info = profile.get("profile") or {}
    skills = profile.get("skills") or {}
    radar = profile.get("research_radar") or {}
    skill_list: list[str] = []
    if isinstance(skills, dict):
        for v in skills.values():
            if isinstance(v, list):
                skill_list.extend(str(x) for x in v)
    keywords = radar.get("keywords") or []
    return (
        f"Applicant: {info.get('full_name', 'Researcher')} ({info.get('degree', '')})\n"
        f"Skills: {', '.join(skill_list[:20])}\n"
        f"Research radar keywords: {', '.join(str(k) for k in keywords[:15])}\n"
    )


async def score_preprints(
    preprint_ids: list[int] | None = None,
    *,
    profile: dict[str, Any] | None = None,
    router: LLMRouter | None = None,
) -> dict[str, Any]:
    """Score preprints 0–100 against `data/user_profile.yaml` via `LLMRouter` (`arxiv_radar`)."""
    prof = profile if profile is not None else load_user_profile()
    prof_summary = _profile_summary_text(prof)
    llm = router or LLMRouter()

    with session_scope() as session:
        stmt = select(ArxivPreprint)
        if preprint_ids:
            stmt = stmt.where(ArxivPreprint.id.in_(preprint_ids))
        else:
            stmt = stmt.where(ArxivPreprint.relevance_score.is_(None))
        rows = session.execute(stmt).scalars().all()
        targets = [
            {
                "id": r.id,
                "arxiv_id": r.arxiv_id,
                "title": r.title,
                "categories": r.categories or [],
                "abstract": (r.abstract or "")[:1800],
            }
            for r in rows
        ]

    scored: list[dict[str, Any]] = []
    for item in targets:
        messages = [
            {
                "role": "system",
                "content": (
                    "Score how relevant this arXiv preprint is to the user's research profile on a 0-100 scale. "
                    "Respond strictly as JSON: "
                    '{"score": 0-100, "matched_topics": ["..."], "rationale": "concise 2-line technical rationale"}.'
                ),
            },
            {
                "role": "user",
                "content": (
                    f"{prof_summary}\n"
                    f"Paper [{item['arxiv_id']}]: {item['title']}\n"
                    f"Categories: {', '.join(item['categories'])}\n"
                    f"Abstract: {item['abstract']}"
                ),
            },
        ]
        try:
            resp = await llm.complete("arxiv_radar", messages, max_tokens=220, temperature=0.1)
            parsed = _extract_json_object(resp.text) or {}
            raw_score = parsed.get("score", 0)
            score_val = max(0.0, min(float(raw_score), 100.0))
            rationale = str(parsed.get("rationale") or "").strip()[:500]
            topics = [str(t).strip() for t in (parsed.get("matched_topics") or []) if str(t).strip()][:8]
        except Exception as exc:
            logger.warning("Scoring failed for %s: %s", item["arxiv_id"], exc)
            score_val = 0.0
            rationale = f"Scoring unavailable: {exc}"
            topics = []

        with session_scope() as session:
            row = session.get(ArxivPreprint, item["id"])
            if row is not None:
                row.relevance_score = round(score_val, 1)
                row.relevance_rationale = rationale
                row.matched_topics = topics
        scored.append({"id": item["id"], "arxiv_id": item["arxiv_id"], "relevance_score": round(score_val, 1)})

    return {"ok": True, "scored_count": len(scored), "scored": scored}


def serialize_briefing(row: ResearchBriefing | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "briefing_date": row.briefing_date,
        "headline": row.headline,
        "bullets": list(row.bullets or []),
        "top_preprint_ids": list(row.top_preprint_ids or []),
        "model_used": row.model_used,
        "telegram_sent_at": row.telegram_sent_at.isoformat() if row.telegram_sent_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def get_latest_briefing() -> dict[str, Any] | None:
    """Return the newest `ResearchBriefing` ordered by `created_at DESC, id DESC`."""
    with session_scope() as session:
        row = session.execute(
            select(ResearchBriefing)
            .order_by(desc(ResearchBriefing.created_at), desc(ResearchBriefing.id))
            .limit(1)
        ).scalar_one_or_none()
        return serialize_briefing(row)


def _format_briefing_telegram_text(briefing: dict[str, Any], *, dry_run: bool) -> str:
    prefix = "[DRY_RUN] " if dry_run else ""
    lines = [f"{prefix}Morning arXiv Radar ({briefing.get('briefing_date')})"]
    if briefing.get("headline"):
        lines.append(briefing["headline"])
    lines.append("")
    for idx, b in enumerate(briefing.get("bullets") or [], start=1):
        aid = b.get("arxiv_id") or ""
        txt = b.get("text") or ""
        lines.append(f"{idx}. [{aid}] {txt}")
    return "\n".join(lines)[:3900]


async def generate_morning_briefing(
    *,
    preprint_ids: list[int] | None = None,
    max_bullets: int = 5,
    router: LLMRouter | None = None,
    push_telegram: bool = False,
    telegram_bot: Any | None = None,
) -> dict[str, Any]:
    """Generate and persist a concise 5-bullet morning briefing over top-scored preprints."""
    now = datetime.now(timezone.utc)
    briefing_date = now.strftime("%Y-%m-%d")

    with session_scope() as session:
        stmt = select(ArxivPreprint)
        if preprint_ids:
            stmt = stmt.where(ArxivPreprint.id.in_(preprint_ids))
        stmt = stmt.order_by(
            ArxivPreprint.relevance_score.desc().nullslast(),
            ArxivPreprint.published_at.desc().nullslast(),
        ).limit(max(1, min(int(max_bullets), 5)))
        rows = session.execute(stmt).scalars().all()
        top_items = [
            {
                "id": r.id,
                "arxiv_id": r.arxiv_id,
                "title": r.title,
                "abs_url": r.abs_url or f"https://arxiv.org/abs/{r.arxiv_id}",
                "score": r.relevance_score,
                "rationale": r.relevance_rationale or (r.abstract or "")[:200],
            }
            for r in rows
        ]

    if not top_items:
        headline = "No fresh arXiv preprints matched your radar window."
        bullets: list[dict[str, Any]] = []
        model_used = "deterministic:empty"
    else:
        llm = router or LLMRouter()
        paper_lines = [
            f"- [{it['arxiv_id']}] (score {it['score'] if it['score'] is not None else 'n/a'}) {it['title']} — {it['rationale']}"
            for it in top_items
        ]
        messages = [
            {
                "role": "system",
                "content": (
                    "Create a crisp 5-bullet morning research briefing explaining why each paper matters. "
                    "Use ONLY the provided papers. Respond strictly as JSON: "
                    '{"headline": "...", "bullets": [{"arxiv_id": "...", "text": "one crisp sentence"}]}.'
                ),
            },
            {"role": "user", "content": "\n".join(paper_lines)},
        ]
        try:
            resp = await llm.complete("arxiv_radar", messages, max_tokens=450, temperature=0.2)
            model_used = f"{resp.provider}/{resp.model}" if resp.provider else "arxiv_radar"
            parsed = _extract_json_object(resp.text) or {}
            headline = str(parsed.get("headline") or f"Top {len(top_items)} arXiv Preprints for {briefing_date}").strip()
            raw_bullets = parsed.get("bullets") or []
        except Exception as exc:
            logger.warning("Briefing synthesis failed, using deterministic fallback: %s", exc)
            model_used = "deterministic:fallback"
            headline = f"Top {len(top_items)} arXiv Preprints for {briefing_date}"
            raw_bullets = []

        by_aid = {it["arxiv_id"]: it for it in top_items}
        bullets = []
        for b in raw_bullets[:5]:
            if not isinstance(b, dict):
                continue
            aid = str(b.get("arxiv_id") or "").strip()
            txt = str(b.get("text") or "").strip()
            ref = by_aid.get(aid)
            if aid and txt and ref:
                bullets.append({
                    "arxiv_id": aid,
                    "title": ref["title"],
                    "abs_url": ref["abs_url"],
                    "text": txt,
                })
        if not bullets:
            for it in top_items[:5]:
                bullets.append({
                    "arxiv_id": it["arxiv_id"],
                    "title": it["title"],
                    "abs_url": it["abs_url"],
                    "text": it["rationale"] or it["title"],
                })

    with session_scope() as session:
        row = ResearchBriefing(
            briefing_date=briefing_date,
            headline=headline[:512],
            bullets=bullets,
            top_preprint_ids=[it["id"] for it in top_items],
            model_used=model_used,
        )
        session.add(row)
        session.flush()
        briefing_id = row.id
        data = serialize_briefing(row)

    telegram_result: dict[str, Any] | None = None
    if push_telegram and data is not None:
        try:
            from backend.integrations.telegram.bot import TelegramApprovalBot

            bot = telegram_bot or TelegramApprovalBot()
            dry_run = bool(get_runtime_config()["dry_run"])
            msg_text = _format_briefing_telegram_text(data, dry_run=dry_run)
            telegram_result = await bot.send_briefing_message(msg_text)
            if telegram_result and telegram_result.get("ok") and telegram_result.get("sent_count", 0) > 0:
                sent_at = datetime.now(timezone.utc)
                with session_scope() as session:
                    brow = session.get(ResearchBriefing, briefing_id)
                    if brow is not None:
                        brow.telegram_sent_at = sent_at
                data["telegram_sent_at"] = sent_at.isoformat()
        except Exception as exc:
            # Never fail a radar scan due to Telegram config or network errors.
            logger.warning("Telegram morning briefing push failed (ignored): %s", exc)
            telegram_result = {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "briefing": data,
        "telegram": telegram_result,
    }
