# AEVRIT 3.2.2 — Security & Social Qualification (`docs/SECURITY_QUALIFICATION.md`)

> Historical qualification. WhatsApp and Instagram are retired from the active product; old rows below describe past behavior, not current availability. Refer to the latest integration report for current connection and write status.

## 1. External Action Authorization Boundary
- **Default Gates**: `SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False` remain strictly enforced across all code paths.
- **Same-Machine Threat Model**: As documented in `tests/security/test_human_approval.py`, `/api/human/session/init` uses an `HttpOnly` cookie which a same-machine script could obtain without an out-of-band human factor (WebAuthn/Windows Hello/TOTP). Therefore, real sends/publishes/calendar writes remain strictly disabled (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`).
- **Hardening Added (`backend/security/approval_token.py`)**: Implemented HMAC-SHA256 payload-bound, destination-bound, **artifact-hash-bound**, actor-bound, expiring, single-use execution tokens blocking agent self-approval (`agent:*` / `aevrit*` / `system`), payload/artifact tampering, expiry, and concurrent double-execution (`tests/security/`: **`60 passed, 0 skipped, 0 failed`**).

## 2. Social & Workspace Integration Audit (Live State)
| Integration | Credential / OAuth Status | Read | Write | Platform / Policy Restrictions |
|---|---|---|---|---|
| **Gmail** | **Connected** (`rik.deb1508@gmail.com`) | Live (`21,002` msgs) | **Disabled** (`SENDS_ENABLED=False`) | Scopes: `readonly`, `send`, `compose` |
| **Google Calendar** | **Connected** (`rik.deb1508@gmail.com`) | Live (`Asia/Kolkata`) | **Disabled** (`CALENDAR_WRITES_ENABLED=False`) | Scope: `calendar.readonly` |
| **LinkedIn** | **Connected** (`Debarghya Das`) | OAuth profile | **Disabled** (`PUBLISHES_ENABLED=False`) | Official OAuth `openid profile email w_member_social` |
| **WhatsApp** | **Companion Only** (`connected: false`) | Local drafts | **Disabled** | Official Cloud API requires Meta Business Portfolio + WABA |
| **Instagram** | **Companion Only** (`connected: false`) | Local calendar | **Disabled** | Graph API requires Business/Creator account + App Review |
