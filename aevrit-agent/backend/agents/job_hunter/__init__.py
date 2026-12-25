"""Job Hunter & Auto-Apply Agent (Phase 4).

Components:
- profile_loader: Loads `data/user_profile.yaml` and parses `.pdf`/`.tex` resume text for scoring
  while enforcing `.pdf`-only upload safety (never uploading raw `.tex` files).
- discovery: Public ATS API clients (Greenhouse, Lever, Ashby), stdlib RSS/Atom parser, and
  public career-page Playwright fallback (no logged-in LinkedIn cookie scraping).
- scorer: LLMRouter fit scorer & tailorer (Gemini primary) with memory feedback injection.
- executor: Hard-gated Playwright auto-apply executor with DRY_RUN simulation and CAPTCHA/OTP
  human handoff (`needs_human_handoff`).
- gmail_tracker: Read-only Gmail thread classifier updating `Application` status idempotently.
"""
