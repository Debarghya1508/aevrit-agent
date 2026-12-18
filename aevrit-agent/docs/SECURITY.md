# AEVRIT 2.0 — Security Architecture

## 1. Loopback & Secret Isolation
- Backend binds strictly to `127.0.0.1:8000`; CORS is pinned to configured Studio origin.
- Secrets, OAuth tokens, and private keys are never committed or logged; `sanitize_memory_text()` scrubs bearer tokens, OAuth tokens, API keys, and SSNs before persistence in Memory or Knowledge chunks.

## 2. Human-Only External Action Gating
- `SENDS_ENABLED = False`, `PUBLISHES_ENABLED = False`, and `CALENDAR_WRITES_ENABLED = False` by default.
- Approval Centre enforces hash-bound, one-time, human-session-authenticated approvals.
- Non-idempotent interrupted DAG steps transition to `approval_required` rather than auto-retrying.

## 3. Skill & Browser Governance
- `validate_skill_markdown()` blocks permission expansion, credential references, arbitrary installs (`pip install`, `npm install`, `curl | sh`), hidden shell execution (`Invoke-Expression`, `subprocess.run`), and fact overrides.
- `browser_intel` enforces read-only isolation, SSRF private/loopback IP blocking, blocked social/auth/payment domains (`linkedin.com`, `accounts.google.com`, etc.), binary download blocking, CAPTCHA halting, and `<UNTRUSTED_WEBPAGE_DATA>` framing.
