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
| **WhatsApp** | **Authorized Cloud API Layer (Disconnected — credentials not configured)** | Official WhatsApp Business Cloud API (`graph.facebook.com/v23.0/{PHONE_NUMBER_ID}/messages`) | **Disabled** (`SENDS_ENABLED=False`) | Connection status, webhook verification endpoint, and approval-gated send path implemented; requires Meta Business Portfolio + WABA + Phone Number ID + System User token to activate. Unofficial bridges (whatsapp-web.js/Baileys) violate ToS and are NOT implemented |
| **LinkedIn** | **Authorized OAuth Layer (Disconnected — app credentials not configured)** | Self-serve 'Share on LinkedIn' (`w_member_social`) + OpenID Connect (`/rest/posts`) | **Disabled** (`PUBLISHES_ENABLED=False`) | OAuth state/PKCE flow, member URN resolution, and approval-gated post endpoint implemented; job scraping, InMail, and connection invitations remain NOT available via public API and are NOT implemented |
| **Instagram** | **Authorized OAuth Layer (Disconnected — app credentials not configured)** | Instagram Graph API with Instagram Login (`instagram_business_basic` + `instagram_business_content_publish`, 2-step container publish) | **Disabled** (`PUBLISHES_ENABLED=False`) | OAuth start/callback/status/disconnect endpoints and container-based publish path implemented; requires Instagram Professional account + Meta app (localhost redirect allowed in Development Mode). Personal accounts unsupported (Basic Display API retired Dec 2024) |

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
