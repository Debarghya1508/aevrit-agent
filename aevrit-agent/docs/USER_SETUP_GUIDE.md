# AEVRIT 3.3.3 — User-Dependent Setup Guide (`docs/USER_SETUP_GUIDE.md`)

External-write gates (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`) remain fail-closed until you complete the relevant enrollment steps below.

---

## 1. Trusted Out-of-Band Human Authorization (Email / Social / Calendar Writes)
Because a same-machine script can access localhost cookies, AEVRIT requires an out-of-band human factor before enabling real sends/publishes:
1. **Your participation**: Enroll a platform authenticator (Windows Hello / WebAuthn security key) or an independent mobile TOTP secret stored outside the agent's readable directory.
2. **Backend wiring**: Store only the verification public key / DPAPI-protected secret in a separate OS-restricted service account, verify assertions before calling `backend.security.approval_token.issue_execution_token(...)`.
3. **Activation**: Only after live verification of tampered-payload rejection, replay denial, and agent self-approval blocking should you toggle `SENDS_ENABLED=True`, `PUBLISHES_ENABLED=True`, or `CALENDAR_WRITES_ENABLED=True`.

---

## 2. WhatsApp Business Cloud API (Optional — Currently Companion-Only)
1. Create a **Meta Developer App** and add the **WhatsApp** product (requires a Meta Business Portfolio account).
2. Copy the **Phone Number ID**, **Permanent System User Access Token**, and **Webhook Verify Token** into your gitignored `aevrit-agent/.env` (`WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`).
3. Expose `/api/connect/whatsapp/webhook` via an approved HTTPS tunnel (e.g. Cloudflare Tunnel) **only when you explicitly want live inbound webhooks**.
4. Verify signature check (`X-Hub-Signature-256`) with a sandbox test number before disabling companion-only mode.

---

## 3. Instagram Graph API (Optional — Currently Companion-Only)
1. Convert your Instagram account to a **Business or Creator** account and link it to a Facebook Page.
2. Add **Instagram Graph API** in the Meta Developer Console and configure the OAuth redirect URI to your loopback callback listener.
3. Add `AEVRIT_INSTAGRAM_CLIENT_ID` and `AEVRIT_INSTAGRAM_CLIENT_SECRET` to gitignored `aevrit-agent/.env`.
4. Complete Meta **App Review** for publishing scopes (`instagram_content_publish`) before enabling live publishing.

---

## 4. Local LLM (Ollama) — Already Configured!
- Ollama `0.40.23` + **`qwen2.5:1.5b`** (`1.09 GiB` VRAM on RTX 3050 6GB) is installed and live.
- Everyday chat automatically routes locally in **Auto** mode with real token-by-token streaming and `keep_alive` (`"5m"` default / `"1m"` low-memory).
- Note: `allow_cloud_processing=False` is respected everywhere — private prompts never silently fall back to cloud Gemini.
