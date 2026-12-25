"""Isolated entrypoint running inside the read-only Docker Playwright sandbox.

Reads `/workspace/input.json`, executes a single bounded Playwright action (`discover` or `apply`)
with Chromium `--disable-dev-shm-usage`, and writes `/workspace/output.json` plus an optional
`/workspace/screenshot.png`. Never clicks submit when `dry_run` is true.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

WORKSPACE = Path("/workspace")
INPUT_PATH = WORKSPACE / "input.json"
OUTPUT_PATH = WORKSPACE / "output.json"
SCREENSHOT_PATH = WORKSPACE / "screenshot.png"

HANDOFF_PATTERNS = [
    ("captcha", re.compile(r"\b(recaptcha|hcaptcha|g-recaptcha|captcha|verify you are human)\b", re.IGNORECASE)),
    ("cloudflare_challenge", re.compile(r"\b(cf-challenge|cloudflare|turnstile|checking your browser)\b", re.IGNORECASE)),
    ("otp_verification", re.compile(r"\b(one[- ]time passcode|enter (the )?otp|verification code|2fa|two[- ]factor)\b", re.IGNORECASE)),
    ("login_wall", re.compile(r"\b(sign in to continue|log in to apply|create an account to apply|please sign in)\b", re.IGNORECASE)),
]


def detect_handoff(html_text: str, url: str) -> str | None:
    haystack = f"{url}\n{html_text or ''}"
    for reason, pat in HANDOFF_PATTERNS:
        if pat.search(haystack):
            return reason
    return None


def main() -> None:
    from playwright.sync_api import sync_playwright

    data = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    action = str(data.get("action") or "discover")
    url = str(data.get("url") or "")
    timeout_ms = int(data.get("timeout_ms") or 15000)
    dry_run = bool(data.get("dry_run", True))

    result: dict = {"ok": False, "action": action, "target_url": url}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-dev-shm-usage", "--no-sandbox"],
        )
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.set_default_timeout(timeout_ms)
        try:
            page.goto(url, wait_until="domcontentloaded")
            if action == "discover":
                links = page.eval_on_selector_all(
                    "a[href]",
                    "els => els.map(e => ({text: (e.innerText || '').trim(), href: e.href}))",
                )
                result = {"ok": True, "action": "discover", "target_url": page.url, "links": links or []}
            else:
                html_text = page.content()
                handoff = detect_handoff(html_text, page.url)
                if handoff:
                    page.screenshot(path=str(SCREENSHOT_PATH), full_page=True)
                    result = {
                        "ok": True,
                        "status": "needs_human_handoff",
                        "handoff_reason": handoff,
                        "target_url": page.url,
                        "screenshot_written": True,
                        "filled_fields": [],
                        "submit_clicked": False,
                    }
                else:
                    filled: list[str] = []
                    fields = data.get("form_fields") or {}
                    selector_map = {
                        "full_name": ["input[name*='name' i]", "input[id*='name' i]"],
                        "email": ["input[type='email']", "input[name*='email' i]"],
                        "phone": ["input[type='tel']", "input[name*='phone' i]"],
                        "location": ["input[name*='location' i]"],
                        "linkedin_url": ["input[name*='linkedin' i]"],
                        "github_url": ["input[name*='github' i]"],
                        "portfolio_url": ["input[name*='portfolio' i]", "input[name*='website' i]"],
                        "cover_letter": ["textarea[name*='cover' i]", "textarea"],
                    }
                    for key, selectors in selector_map.items():
                        val = str(fields.get(key) or "").strip()
                        if not val:
                            continue
                        for sel in selectors:
                            try:
                                loc = page.locator(sel).first
                                if loc.count() > 0 and loc.is_visible():
                                    loc.fill(val)
                                    filled.append(key)
                                    break
                            except Exception:
                                continue

                    resume_ws = data.get("resume_pdf_workspace_path")
                    if resume_ws and Path(resume_ws).exists():
                        try:
                            fi = page.locator("input[type='file']").first
                            if fi.count() > 0:
                                fi.set_input_files(resume_ws)
                                filled.append("resume_pdf")
                        except Exception:
                            pass

                    post_handoff = detect_handoff(page.content(), page.url)
                    if post_handoff:
                        page.screenshot(path=str(SCREENSHOT_PATH), full_page=True)
                        result = {
                            "ok": True,
                            "status": "needs_human_handoff",
                            "handoff_reason": post_handoff,
                            "target_url": page.url,
                            "screenshot_written": True,
                            "filled_fields": filled,
                            "submit_clicked": False,
                        }
                    elif dry_run:
                        page.screenshot(path=str(SCREENSHOT_PATH), full_page=True)
                        result = {
                            "ok": True,
                            "status": "completed",
                            "dry_run": True,
                            "target_url": page.url,
                            "screenshot_written": True,
                            "filled_fields": filled,
                            "submit_clicked": False,
                        }
                    else:
                        clicked = False
                        for sel in ["button[type='submit']", "input[type='submit']", "button:has-text('Submit')"]:
                            try:
                                btn = page.locator(sel).first
                                if btn.count() > 0 and btn.is_visible():
                                    btn.click()
                                    clicked = True
                                    break
                            except Exception:
                                continue
                        page.screenshot(path=str(SCREENSHOT_PATH), full_page=True)
                        result = {
                            "ok": True,
                            "status": "completed" if clicked else "needs_human_handoff",
                            "handoff_reason": None if clicked else "submit_button_not_found",
                            "dry_run": False,
                            "target_url": page.url,
                            "screenshot_written": True,
                            "filled_fields": filled,
                            "submit_clicked": clicked,
                        }
        finally:
            context.close()
            browser.close()

    OUTPUT_PATH.write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main()
