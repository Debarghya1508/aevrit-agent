# AEVRIT — Integration Status

**Last verified:** 2026-12-18

## Live vs Mocked vs Companion vs Disconnected Matrix

| Integration / Module | Current State | Auth / Scope | External Writes | Notes & Blockers |
|---|---|---|---|---|
| **Aevrit Core (Hermes)** | **Live** | Hermes CLI `v1.0.5` (`%LOCALAPPDATA%\hermes\bin\hermes.exe`) | N/A | Multi-turn `--resume`, `live-system guard` documented; streaming not supported |
| **Aevrit Mail (Gmail)** | **Live (Read & Draft)** | Google OAuth (`gmail.readonly`, `gmail.compose`) | **Disabled** (`SENDS_ENABLED=False`) | Testing-mode refresh tokens expire every 7 days; real sends blocked in code |
| **Google Calendar** | **Live (Read-Only)** | Separate OAuth (`calendar.readonly` as `rik.deb1508@gmail.com`) | **Disabled** (`CALENDAR_WRITES_ENABLED=False`) | Connected cleanly; local `.ics` & editable drafts active |
| **Aevrit Career** | **Live (Local) + Permitted Feeds** | Local SQLite + Gmail/public JSON/RSS/manual | **Disabled** (no auto-apply) | Verified-fact `.docx` tailoring (A14 guard); no LinkedIn scraping |
| **Aevrit Memory & Skills** | **Live (Local SQLite + `SKILL.md`)** | Local SQLite + `%LOCALAPPDATA%\hermes` skills | **Blocked** (skills cannot grant permissions) | Supports `predefined_handler`, `procedure_loaded`, and `hermes_session_executed` |
| **Aevrit Flow (Scheduler)** | **Live (APScheduler Single Authority)** | Local SQLite (`hermes cron` = 0 jobs) | **Disabled** (local drafts only) | Jobs cannot run while laptop is powered off or asleep |
| **WhatsApp** | **Authorized Cloud API Layer (Disconnected — credentials not configured)** | Official WhatsApp Business Cloud API (`graph.facebook.com/v23.0/{PHONE_NUMBER_ID}/messages`) | **Disabled** (`SENDS_ENABLED=False`) | Connection status, webhook verification (`hub.*` GET), **signed POST ingestion** (`X-Hub-Signature-256` HMAC, fails closed without `AEVRIT_WHATSAPP_APP_SECRET`), message-id **dedup store** (`whatsapp_inbound` table), inbound listing, and approval-gated send path implemented and covered by synthetic provider-shaped tests. Requires Meta Business Portfolio + WABA + Phone Number ID + app secret + System User token to activate; **webhooks additionally require a public HTTPS tunnel** (ngrok/cloudflared → `127.0.0.1:8000`). Unofficial bridges (whatsapp-web.js/Baileys) violate ToS and are NOT implemented |
| **LinkedIn** | **Authorized OAuth Layer (Disconnected — app credentials not configured)** | Self-serve 'Share on LinkedIn' (`w_member_social`) + OpenID Connect (`/rest/posts`) | **Disabled** (`PUBLISHES_ENABLED=False`) | OAuth state flow, member URN resolution, and approval-gated post endpoint implemented; **loopback callback listener** (`scripts/oauth_callback_listener.py`, `127.0.0.1:8766`) tested with provider-shaped redirects incl. user-cancel (`error=access_denied`). Full OAuth flow verified with mocks; live authorization pending user app setup. Job scraping, InMail, and connection invitations remain NOT available via public API and are NOT implemented |
| **Instagram** | **Authorized OAuth Layer (Disconnected — app credentials not configured)** | Instagram Graph API with Instagram Login (`instagram_business_basic` + `instagram_business_content_publish`, 2-step container publish) | **Disabled** (`PUBLISHES_ENABLED=False`) | OAuth start/callback/status/disconnect endpoints and container-based publish path implemented; same loopback callback listener applies. Full OAuth flow verified with mocks; live authorization pending user app setup. Requires Instagram Professional account + Meta app (localhost redirect allowed in Development Mode). Personal accounts unsupported (Basic Display API retired Dec 2024) |

## Social Platform Setup Steps Required from User

### WhatsApp (WhatsApp Business Cloud API)
1. Create a Meta app at `developers.facebook.com` with the **WhatsApp** product and link a Meta Business Portfolio.
2. In **WhatsApp → API Setup**, note the sandbox **Phone Number ID**, **WABA ID**, and temporary access token (free test number, up to 5 verified recipients in Development Mode).
3. For a permanent token: create a **System User** in Meta Business Settings, assign the app + WABA, and generate a token with `whatsapp_business_messaging` + `whatsapp_business_management`.
4. Add to `.env`:
   - `AEVRIT_WHATSAPP_PHONE_NUMBER_ID=...`
   - `AEVRIT_WHATSAPP_ACCESS_TOKEN=...`
   - `AEVRIT_WHATSAPP_VERIFY_TOKEN=...` (for webhook verification)
5. Webhooks require a **public HTTPS URL** (e.g. ngrok/cloudflared tunnel to `http://127.0.0.1:8000/api/connect/whatsapp/webhook`); localhost cannot receive Meta webhooks directly.
6. Real message sending remains blocked (`SENDS_ENABLED=False`) until the trustworthy human-approval boundary is qualified.

### Instagram (Instagram Graph API with Instagram Login)
1. Convert your Instagram account to **Professional** (Business or Creator); personal accounts are unsupported (Basic Display API retired Dec 2024).
2. Create a Meta app with the **Instagram** product (`instagram_business_basic`, `instagram_business_content_publish`); add `http://localhost:8766/callback` as a Valid OAuth Redirect URI (Development Mode allows app admins/testers only).
3. Add to `.env`: `AEVRIT_INSTAGRAM_CLIENT_ID=...` and `AEVRIT_INSTAGRAM_CLIENT_SECRET=...`.
4. In Studio → **Connect** → **Instagram**, click **Connect Instagram**, complete consent, and paste the redirected `http://localhost:8766/callback?code=…&state=…` URL into the **Complete Connection** field.
5. Publishing remains disabled (`PUBLISHES_ENABLED=False`); local caption & content-calendar drafts stay active (25 posts/24h platform limit applies when enabled).

### LinkedIn ('Share on LinkedIn' self-serve)
1. Create an app at `developer.linkedin.com` (requires a LinkedIn Company Page) and request the self-serve products: **Share on LinkedIn** (`w_member_social`) and **Sign In with LinkedIn using OpenID Connect**.
2. Under **Auth**, add `http://localhost:8766/callback` as an Authorized redirect URL.
3. Add to `.env`: `AEVRIT_LINKEDIN_CLIENT_ID=...` and `AEVRIT_LINKEDIN_CLIENT_SECRET=...`.
4. In Studio → **Connect** → **LinkedIn**, click **Connect LinkedIn**, complete consent, and paste the redirected URL to complete the connection (member URN resolved via `/v2/userinfo`).
5. Publishing remains disabled (`PUBLISHES_ENABLED=False`); job scraping, InMail, and automated connection invitations are NOT available via public API and are NOT implemented.

## Steps Required from User for Live Google Calendar OAuth

1. Ensure your Google Cloud OAuth Desktop client JSON (`secrets/client_secret.json`) has the **Google Calendar API** enabled in Google Cloud Console and your Google account added as a Test User.
2. Start AEVRIT (`.\scripts\start_aevrit.ps1`) and open **Calendar** in Studio (`http://localhost:5173`).
3. Click **Connect Google Calendar** (or call `POST /api/calendar/auth/start`), complete browser OAuth consent for `calendar.readonly`, and confirm the status badge updates to `Connected`.
4. Live event creation remains disabled (`CALENDAR_WRITES_ENABLED=False`); use **Export `.ics`** to import drafted events into Google Calendar manually.

## Phase 10 — Social Connection Qualification (2026-12-18)

### What was verified with tests (all mocked/synthetic — no live calls)

| Contract item | Status | Evidence |
|---|---|---|
| WhatsApp `hub.mode/hub.verify_token/hub.challenge` GET verification | ✅ Tested | 403 on wrong token, challenge echo on match (`test_whatsapp_webhook_verification`) |
| WhatsApp inbound POST events | ✅ Implemented + tested | `POST /api/connect/whatsapp/webhook`; parses Cloud API v23.0 shape; status-only payloads ignored (`test_whatsapp_parse_ignores_status_only_payloads`) |
| `X-Hub-Signature-256` signature validation | ✅ Tested | HMAC-SHA256 over raw body; 403 on missing/wrong signature and tampered body; **fails closed** when `AEVRIT_WHATSAPP_APP_SECRET` unset (`test_whatsapp_webhook_post_requires_valid_signature`, `test_whatsapp_app_secret_unset_fails_closed`) |
| Event deduplication by `message.id` | ✅ Tested | Redelivered event saved once; `whatsapp_inbound` SQLite table; `GET /api/connect/whatsapp/inbound` lists normalized messages (`test_whatsapp_inbound_dedup_and_listing`) |
| IG/LinkedIn OAuth state + token exchange + reconnect | ✅ Tested (mocked) | Invalid state → 400; mocked exchange → token stored → status `connected` → disconnect clears (`test_instagram_linkedin_oauth_state_and_mocked_exchange`) |
| Loopback callback listener | ✅ Tested | `scripts/oauth_callback_listener.py` (127.0.0.1:8766) forwards `code`/`state` to the backend exchange endpoint and exits after the first callback, including the user-cancel path (`error=access_denied` → no exchange attempted) (`test_oauth_callback_listener_forwards_code_and_state`) |
| Send/publish approval gates | ✅ Tested | `/whatsapp/send`, `/instagram/publish`, `/linkedin/post` → 403 while `SENDS_ENABLED`/`PUBLISHES_ENABLED` are False |

No real message, post, or publish was sent during testing. Tokens stay under the isolated `AEVRIT_TOKEN_DIR` and out of Git/logs.

### OAuth browser flow — what is verified vs. pending

- **Verified locally (mocked):** redirect URI handling, `state` generation and single-use validation, callback listener handshake, token exchange request shape, member URN resolution (LinkedIn `/v2/userinfo`), disconnect/reconnect behaviour.
- **Pending (requires live credentials):** the actual provider-side consent screens and token issuance — blocked only on the user's developer-app setup below.

### Which platform to connect FIRST: **LinkedIn**

LinkedIn is the only one of the three that needs **no paid service, no public HTTPS endpoint, and no app review** for this scope:

| | LinkedIn | Instagram | WhatsApp |
|---|---|---|---|
| Public HTTPS endpoint needed | **No** (loopback redirect OK) | No (loopback OK in Dev Mode) | **Yes** — Meta must POST webhooks to a public URL |
| Paid service | **No** | No | Messaging costs apply per conversation beyond the free tier |
| App review required | **No** — self-serve products | Yes, for users other than app admins/testers | Business verification for production scale |
| Pre-approval testing | **Full flow** (own member token) | Dev Mode: own account only | Sandbox send to ≤5 verified recipients only |

**Exact prerequisites (LinkedIn):**
1. A LinkedIn account (you have one) — a **Company Page is required** to create a developer app; you can create a bare page in ~2 minutes during the flow.
2. At `developer.linkedin.com` → **Create app**: fill name, logo, Company Page, then under **Products** request **"Share on LinkedIn"** and **"Sign In with LinkedIn using OpenID Connect"** (both are self-serve, granted instantly).
3. Under **Auth → Redirect URLs**, add exactly `http://localhost:8766/callback`.
4. Copy **Client ID** / **Client Secret** into `.env` as `AEVRIT_LINKEDIN_CLIENT_ID` / `AEVRIT_LINKEDIN_CLIENT_SECRET`, then restart the backend.

**What you will click/configure:** create app → request 2 products → add redirect URL → put credentials in `.env` → in Studio → **Connect → LinkedIn → Connect LinkedIn** (opens consent in browser; the local listener captures the redirect — no copy-pasting codes). Alternatively run `python scripts/oauth_callback_listener.py linkedin` in a terminal and paste nothing.

**What can be tested before any approval/review:** full account connection, live member-URN resolution, `Connected` status in Studio, and the gated post path (which stays 403 until `PUBLISHES_ENABLED=True` is set by you deliberately).

**WhatsApp & Instagram follow after LinkedIn**, and each needs the pieces in their setup sections above (WhatsApp additionally needs a tunnel such as cloudflared/ngrok for webhook delivery — this exposes a public URL and must be a deliberate, explained step, not done silently).
# Current status

WhatsApp has been retired from the active product. Its routes and connection workflow are unavailable; existing local records and credentials are preserved. The WhatsApp setup material below is historical and must not be used to reactivate it. Gmail and Calendar connection and write status should be checked in the application. LinkedIn requires a connected, authorized account; publishing remains blocked until its approval path is qualified.

