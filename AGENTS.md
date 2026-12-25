# AEVRIT / JARVIS-Hermes Agent Guidelines

## Core Principles
1. **Intelligence That Evolves**: Focus on learning from user feedback and creating reusable skills.
2. **Privacy First**: Maintain local persistence and ensure sensitive data stays on the device.
3. **Autonomy with Approval**: Execute multi-step workflows but always request approval for consequential external actions.
4. **Hermes-Powered**: Reuse and extend the official Hermes Agent infrastructure.

## Non-Negotiable Safety Invariants
1. **HARD APPROVAL GATE**: No external side effect (sending an email, submitting a job application, creating a calendar event, or posting externally) may execute unless the corresponding record in SQLite has `status == "approved"`, a non-null `decided_at` timestamp, and a valid cryptographic `approval_token`. Any violation in the executor layer MUST raise `PermissionError`. Never create bypass flags or auto-approve hooks.
2. **DRY-RUN DEFAULT**: `AEVRIT_DRY_RUN=true` must be the default in `.env.example` and runtime config, and globally overrides legacy live-write flags until explicitly toggled off. In dry-run mode, executors simulate final submission, log the exact payload, and capture screenshots without dispatching emails or clicking final submit buttons.
3. **RATE LIMITS & DEDUPLICATION**:
   - Never queue or send an email to the same professor email address more than once within 30 days.
   - Enforce a configurable daily outbound email cap (default: 10/day) and job application cap (default: 15/day).
   - Never queue duplicate job URLs.
4. **ZERO HALLUCINATED CITATIONS**: Professor outreach emails must only reference papers verified from OpenAlex, Semantic Scholar, or arXiv API responses stored in `PaperSource` / `payload["grounded_sources"]`.
5. **SECRETS HYGIENE**: Never hardcode API keys, OAuth tokens, HMAC keys, or cookies. Load strictly from `.env`, OS keyring / protected local secret file, or Hermes's secret store.

## Module Responsibilities
- **Aevrit Core**: Central Hermes-powered agent runtime and multi-model router (`backend/llm_router/`).
- **Aevrit Mail**: Highest priority. Gmail integration via OAuth.
- **Aevrit Career / Job Hunter**: Flagship workflow. Internship/Job discovery (ATS APIs, RSS, Playwright), Gemini fit scoring, tailoring, dry-run/live auto-apply with human handoff.
- **Professor Outreach**: OpenAlex/Semantic Scholar/arXiv discovery, citation-grounded drafting, 30-day cooldown, Gmail OAuth2 dispatch, and 10-day reply-checked follow-up staging.
- **Aevrit Connect**: LinkedIn and companion workflows.
- **Aevrit Studio**: Premium Vite + React 19 dashboard (`aevrit-agent/frontend/`).

## Security Guidelines
- Never store secrets or API keys in general memory or logs.
- Never use a hardcoded fallback for `AEVRIT_APPROVAL_HMAC_KEY`.
- Bind local services to loopback interfaces (`127.0.0.1`).
- Use OS-protected credential storage / protected local key files.
- All external actions (sending emails, submitting applications, posts, calendar writes) MUST be approved via the Approval Centre.
- Telegram quick-approve bridges must fail closed when `AEVRIT_TELEGRAM_ALLOWED_CHAT_IDS` is empty.

## Engineering & Verification Standards
- **Backend**: Python 3.12+, FastAPI, SQLite (WAL mode), Pydantic v2, Playwright, async/await throughout.
- **Frontend**: Vite + React 19 + TypeScript + Tailwind CSS v4 (`aevrit-agent/frontend/`).
- After completing every phase, run `pytest` inside `aevrit-agent/` for backend checks and `npm run build` inside `aevrit-agent/frontend/` for frontend checks before reporting completion. Fix all failures before moving on.

## Collaboration
- Maintain `PROGRESS.md` and `ROADMAP.md` at every implementation checkpoint.
- Use descriptive commit messages.
- Document architectural decisions in `docs/ARCHITECTURE.md`.
