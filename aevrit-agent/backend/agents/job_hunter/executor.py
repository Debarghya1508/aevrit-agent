"""Hard-gated Playwright Auto-Apply Executor for Job Hunter (`backend/agents/job_hunter/executor.py`).

Safety invariants:
- Enforces `assert_executable_approval(...)` (status == 'approved', non-null decided_at,
  human actor, valid single-use HMAC token, canonical payload hash match).
- Enforces live `RuntimeConfig` daily job application cap (default 15/day) and
  `check_duplicate_job_url(...)`.
- Rejects raw `.tex` resume uploads (`.pdf` only).
- Detects CAPTCHA / Cloudflare challenge / OTP / login wall -> NEVER attempts bypass.
  Immediately halts, saves screenshot to `data/screenshots/`, transitions approval to
  `needs_human_handoff` with `handoff_reason` and target URL, and emits `ApprovalEvent`.
- In `DRY_RUN=true`: fills form fields, captures pre-submit screenshot, logs full payload
  and screenshot filename into `execution_result` and `JobApplicationRun(dry_run=True)`, and
  marks `completed` WITHOUT clicking the final submit button.
- In `DRY_RUN=false`: clicks submit, captures confirmation screenshot, records
  `JobApplicationRun`, and creates/updates the `Application` row.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.agents.job_hunter.profile_loader import ResumeUploadError, validate_resume_pdf_upload
from backend.approvals import service as approval_service
from backend.approvals.executor import assert_executable_approval
from backend.approvals.guards import check_daily_cap, check_duplicate_job_url, normalize_url
from backend.core.configuration import get_settings
from backend.core.runtime_config import get_runtime_config
from backend.database.models import Application, JobApplicationRun
from backend.database.session import session_scope

DEFAULT_TIMEOUT_MS = 15000

_HANDOFF_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("captcha", re.compile(r"\b(recaptcha|hcaptcha|g-recaptcha|captcha|verify you are human)\b", re.IGNORECASE)),
    ("cloudflare_challenge", re.compile(r"\b(cf-challenge|cloudflare|turnstile|checking your browser)\b", re.IGNORECASE)),
    ("otp_verification", re.compile(r"\b(one[- ]time passcode|enter (the )?otp|verification code|2fa|two[- ]factor)\b", re.IGNORECASE)),
    ("login_wall", re.compile(r"\b(sign in to continue|log in to apply|create an account to apply|please sign in)\b", re.IGNORECASE)),
]


def detect_handoff_wall(html_content: str, page_url: str = "") -> str | None:
    """Detect CAPTCHA, Cloudflare challenge, OTP, or login walls. Never attempts bypass."""
    haystack = f"{page_url}\n{html_content or ''}"
    for reason, pat in _HANDOFF_PATTERNS:
        if pat.search(haystack):
            return reason
    return None


def _screenshot_filename(approval_id: str, tag: str) -> str:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", approval_id)[:16]
    safe_tag = re.sub(r"[^a-zA-Z0-9_-]", "", tag)[:24]
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    return f"job_{safe_id}_{safe_tag}_{ts}.png"


async def _run_playwright_apply(
    *,
    approval_id: str,
    application_url: str,
    form_fields: dict[str, str],
    resume_pdf_path: str | None,
    dry_run: bool,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> dict[str, Any]:
    """Isolated Playwright browser run honoring `playwright_sandbox_mode` (`auto|docker_required|local`)."""
    from backend.agents.job_hunter.sandbox_runner import (
        SandboxUnavailableError,
        detect_docker_sandbox_status,
        run_playwright_in_sandbox,
    )

    sandbox_mode = str(get_runtime_config().get("playwright_sandbox_mode") or "auto")
    screenshots_dir = get_settings().screenshots_dir
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    if sandbox_mode in {"auto", "docker_required"}:
        st = detect_docker_sandbox_status()
        if st.get("available"):
            fname = _screenshot_filename(approval_id, "sandbox_dry_run" if dry_run else "sandbox_apply")
            sb_res = await run_playwright_in_sandbox(
                {
                    "action": "apply",
                    "url": application_url,
                    "form_fields": form_fields,
                    "dry_run": dry_run,
                    "timeout_ms": timeout_ms,
                },
                resume_pdf_path=resume_pdf_path,
                screenshot_dest=screenshots_dir / fname,
            )
            shot_list = [fname] if sb_res.get("screenshot_written") else []
            return {
                "status": sb_res.get("status", "failed"),
                "handoff_reason": sb_res.get("handoff_reason"),
                "dry_run": dry_run,
                "target_url": sb_res.get("target_url", application_url),
                "screenshot_paths": shot_list,
                "filled_fields": list(sb_res.get("filled_fields") or []),
                "submit_clicked": bool(sb_res.get("submit_clicked", False)),
                "sandbox_used": True,
                "sandbox_mode": sandbox_mode,
            }
        if sandbox_mode == "docker_required":
            raise SandboxUnavailableError(
                f"playwright_sandbox_mode=docker_required but Docker sandbox unavailable ({st.get('reason')})."
            )

    from playwright.async_api import async_playwright

    screenshots: list[str] = []
    filled_fields: list[str] = []
    submit_clicked = False

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 900})
        page = await context.new_page()
        page.set_default_timeout(timeout_ms)
        try:
            await page.goto(application_url, wait_until="domcontentloaded")
            html_text = await page.content()
            handoff_reason = detect_handoff_wall(html_text, page.url)
            if handoff_reason:
                fname = _screenshot_filename(approval_id, f"handoff_{handoff_reason}")
                await page.screenshot(path=str(screenshots_dir / fname), full_page=True)
                screenshots.append(fname)
                return {
                    "status": "needs_human_handoff",
                    "handoff_reason": handoff_reason,
                    "target_url": page.url,
                    "screenshot_paths": screenshots,
                    "filled_fields": filled_fields,
                    "submit_clicked": False,
                }

            # Best-effort form filling for common ATS selectors
            selector_map = {
                "full_name": ["input[name*='name' i]", "input[id*='name' i]", "input[aria-label*='name' i]"],
                "email": ["input[type='email']", "input[name*='email' i]", "input[id*='email' i]"],
                "phone": ["input[type='tel']", "input[name*='phone' i]", "input[id*='phone' i]"],
                "location": ["input[name*='location' i]", "input[id*='location' i]"],
                "linkedin_url": ["input[name*='linkedin' i]", "input[id*='linkedin' i]"],
                "github_url": ["input[name*='github' i]", "input[id*='github' i]"],
                "portfolio_url": ["input[name*='portfolio' i]", "input[name*='website' i]"],
                "cover_letter": ["textarea[name*='cover' i]", "textarea[id*='cover' i]", "textarea"],
            }
            for key, selectors in selector_map.items():
                val = str(form_fields.get(key) or "").strip()
                if not val:
                    continue
                for sel in selectors:
                    try:
                        loc = page.locator(sel).first
                        if await loc.count() > 0 and await loc.is_visible():
                            await loc.fill(val)
                            filled_fields.append(key)
                            break
                    except Exception:
                        continue

            # Upload PDF resume if present on disk
            if resume_pdf_path and Path(resume_pdf_path).exists():
                try:
                    file_input = page.locator("input[type='file']").first
                    if await file_input.count() > 0:
                        await file_input.set_input_files(resume_pdf_path)
                        filled_fields.append("resume_pdf")
                except Exception:
                    pass

            # Re-check for CAPTCHA/OTP after filling form fields
            post_html = await page.content()
            handoff_reason = detect_handoff_wall(post_html, page.url)
            if handoff_reason:
                fname = _screenshot_filename(approval_id, f"handoff_{handoff_reason}")
                await page.screenshot(path=str(screenshots_dir / fname), full_page=True)
                screenshots.append(fname)
                return {
                    "status": "needs_human_handoff",
                    "handoff_reason": handoff_reason,
                    "target_url": page.url,
                    "screenshot_paths": screenshots,
                    "filled_fields": filled_fields,
                    "submit_clicked": False,
                }

            # DRY_RUN: capture pre-submit screenshot and NEVER click final submit
            if dry_run:
                fname = _screenshot_filename(approval_id, "dry_run_presubmit")
                await page.screenshot(path=str(screenshots_dir / fname), full_page=True)
                screenshots.append(fname)
                return {
                    "status": "completed",
                    "dry_run": True,
                    "target_url": page.url,
                    "screenshot_paths": screenshots,
                    "filled_fields": filled_fields,
                    "submit_clicked": False,
                }

            # LIVE MODE: click final submit button
            submit_selectors = [
                "button[type='submit']",
                "input[type='submit']",
                "button:has-text('Submit Application')",
                "button:has-text('Submit')",
            ]
            for sel in submit_selectors:
                try:
                    btn = page.locator(sel).first
                    if await btn.count() > 0 and await btn.is_visible():
                        await btn.click()
                        submit_clicked = True
                        break
                except Exception:
                    continue

            if not submit_clicked:
                fname = _screenshot_filename(approval_id, "handoff_no_submit")
                await page.screenshot(path=str(screenshots_dir / fname), full_page=True)
                screenshots.append(fname)
                return {
                    "status": "needs_human_handoff",
                    "handoff_reason": "submit_button_not_found",
                    "target_url": page.url,
                    "screenshot_paths": screenshots,
                    "filled_fields": filled_fields,
                    "submit_clicked": False,
                }

            await page.wait_for_timeout(1000)
            fname = _screenshot_filename(approval_id, "submitted")
            await page.screenshot(path=str(SETTINGS.screenshots_dir / fname), full_page=True)
            screenshots.append(fname)
            return {
                "status": "completed",
                "dry_run": False,
                "target_url": page.url,
                "screenshot_paths": screenshots,
                "filled_fields": filled_fields,
                "submit_clicked": True,
            }
        finally:
            await context.close()
            await browser.close()


def _upsert_application_applied(opportunity_id: int | None, note: str) -> None:
    if not opportunity_id:
        return
    with session_scope() as session:
        existing = session.execute(
            select(Application).where(Application.opportunity_id == int(opportunity_id))
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                Application(
                    opportunity_id=int(opportunity_id),
                    status="applied",
                    notes=note,
                )
            )
        else:
            existing.status = "applied"
            existing.notes = f"{existing.notes}\n{note}".strip() if existing.notes else note


def execute_job_apply_approval(
    approval_id: str,
    *,
    actor: str,
    token: str | None = None,
    consume_token: bool = True,
    gate_already_consumed: bool = False,
) -> dict[str, Any]:
    """Execute an approved `job_apply` action under the hard gate & live RuntimeConfig."""
    rt_cfg = get_runtime_config()
    dry_run = bool(rt_cfg["dry_run"])

    if not gate_already_consumed:
        snapshot = assert_executable_approval(
            approval_id,
            actor=actor,
            token=token,
            consume_token=consume_token,
            enforce_guards=False,
        )
        payload = snapshot["payload"]
        payload_hash = snapshot["payload_hash"]
    else:
        item = approval_service.get_approval(approval_id)
        if item is None:
            raise PermissionError(f"Hard approval gate violation: approval '{approval_id}' not found.")
        payload = dict(item.get("payload") or {})
        payload_hash = item.get("payload_hash") or ""

    app_url = normalize_url(str(payload.get("application_url") or payload.get("to") or ""))
    if not app_url:
        raise ValueError("Cannot execute job_apply: missing application_url in payload.")

    # Enforce live daily cap (default 15/day) and duplicate URL guard immediately before run
    check_daily_cap("job_apply", action_type="job_apply", exclude_approval_id=approval_id)
    check_duplicate_job_url(app_url, exclude_approval_id=approval_id)

    # Hard-reject raw .tex upload
    raw_pdf = payload.get("resume_pdf_path")
    try:
        resolved_pdf, pdf_warning = validate_resume_pdf_upload(raw_pdf)
    except ResumeUploadError:
        raise

    opportunity_id = payload.get("opportunity_id")
    ats_type = str(payload.get("ats_type") or "generic")[:32]
    form_fields = payload.get("form_fields") if isinstance(payload.get("form_fields"), dict) else {}

    exec_id, _ = approval_service.begin_execution("job_apply", payload, approval_id=approval_id)
    started_at = datetime.now(timezone.utc)

    with session_scope() as session:
        run_row = JobApplicationRun(
            opportunity_id=int(opportunity_id) if opportunity_id is not None else 0,
            approval_id=exec_id,
            application_url=app_url,
            ats_type=ats_type,
            status="executing",
            dry_run=dry_run,
            screenshot_paths=[],
            form_fields=form_fields,
            started_at=started_at,
        )
        session.add(run_row)
        session.flush()
        run_id = run_row.id

    try:
        pw_result = asyncio.run(
            _run_playwright_apply(
                approval_id=exec_id,
                application_url=app_url,
                form_fields={k: str(v) for k, v in form_fields.items()},
                resume_pdf_path=resolved_pdf,
                dry_run=dry_run,
            )
        )
    except RuntimeError:
        # Handle running inside an existing event loop
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pw_result = pool.submit(
                asyncio.run,
                _run_playwright_apply(
                    approval_id=exec_id,
                    application_url=app_url,
                    form_fields={k: str(v) for k, v in form_fields.items()},
                    resume_pdf_path=resolved_pdf,
                    dry_run=dry_run,
                ),
            ).result()
    except Exception as exc:
        finished_at = datetime.now(timezone.utc)
        with session_scope() as session:
            run_row = session.get(JobApplicationRun, run_id)
            if run_row is not None:
                run_row.status = "failed"
                run_row.handoff_reason = str(exc)
                run_row.finished_at = finished_at
        approval_service.append_approval_event(
            exec_id,
            f"Playwright execution failed: {type(exc).__name__}: {exc}",
            level="error",
            stage="playwright",
        )
        approval_service.complete_execution(exec_id, "job_apply", payload_hash, False, error=str(exc))
        raise

    finished_at = datetime.now(timezone.utc)
    final_status = pw_result.get("status", "failed")
    screenshots = list(pw_result.get("screenshot_paths") or [])
    handoff_reason = pw_result.get("handoff_reason")

    with session_scope() as session:
        run_row = session.get(JobApplicationRun, run_id)
        if run_row is not None:
            run_row.status = final_status
            run_row.screenshot_paths = screenshots
            run_row.handoff_reason = handoff_reason
            run_row.finished_at = finished_at

    result_payload: dict[str, Any] = {
        "dry_run": dry_run,
        "simulated": dry_run,
        "action_type": "job_apply",
        "application_url": app_url,
        "target_url": pw_result.get("target_url", app_url),
        "ats_type": ats_type,
        "status": final_status,
        "handoff_reason": handoff_reason,
        "screenshot_paths": screenshots,
        "filled_fields": pw_result.get("filled_fields", []),
        "submit_clicked": bool(pw_result.get("submit_clicked", False)),
        "form_fields": form_fields,
        "resume_pdf_path": resolved_pdf,
        "resume_warning": pdf_warning,
        "run_id": run_id,
        "payload_hash": payload_hash,
        "sandbox_used": bool(pw_result.get("sandbox_used", False)),
        "sandbox_mode": str(pw_result.get("sandbox_mode") or get_runtime_config().get("playwright_sandbox_mode") or "auto"),
    }

    if final_status == "needs_human_handoff":
        approval_service.transition_status(
            exec_id,
            "needs_human_handoff",
            stage="handoff",
            message=f"Human handoff required ({handoff_reason}) at {result_payload['target_url']}.",
            level="warning",
            execution_result=result_payload,
        )
        return {"executed": False, "needs_human_handoff": True, "dry_run": dry_run, "result": result_payload}

    if dry_run:
        result_payload["message"] = (
            "DRY_RUN=true: filled form fields and captured pre-submit screenshot; "
            "final submit button was NOT clicked."
        )
        approval_service.append_approval_event(
            exec_id,
            result_payload["message"],
            stage="dry_run",
            meta={"screenshot_paths": screenshots, "filled_fields": result_payload["filled_fields"]},
        )
    else:
        _upsert_application_applied(
            int(opportunity_id) if opportunity_id is not None else None,
            f"Submitted via Job Hunter (approval {exec_id}, run {run_id}).",
        )
        approval_service.append_approval_event(
            exec_id,
            f"Job application submitted at {app_url} (run {run_id}).",
            stage="submitted",
            meta={"screenshot_paths": screenshots, "run_id": run_id},
        )

    approval_service.complete_execution(exec_id, "job_apply", payload_hash, True, result_payload)
    return {"executed": True, "dry_run": dry_run, "result": result_payload}
