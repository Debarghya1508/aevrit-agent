# AEVRIT 3.3.3 — User-Dependent Setup Guide (`docs/USER_SETUP_GUIDE.md`)

External-write gates (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`) remain fail-closed until you complete the relevant enrollment steps below.

---

## 1. Trusted Out-of-Band Human Authorization (Email / Social / Calendar Writes)
Because a same-machine script can access localhost cookies, AEVRIT requires an out-of-band human factor before enabling real sends/publishes:
1. **Your participation**: Enroll a platform authenticator (Windows Hello / WebAuthn security key) or an independent mobile TOTP secret stored outside the agent's readable directory.
2. **Backend wiring**: Store only the verification public key / DPAPI-protected secret in a separate OS-restricted service account, verify assertions before calling `backend.security.approval_token.issue_execution_token(...)`.
3. **Activation**: Only after live verification of tampered-payload rejection, replay denial, and agent self-approval blocking should you toggle `SENDS_ENABLED=True`, `PUBLISHES_ENABLED=True`, or `CALENDAR_WRITES_ENABLED=True`.

---

WhatsApp and Instagram are retired from active AEVRIT integrations. Existing user data is preserved.

---

## 4. Local LLM (Ollama) — Already Configured!
- Ollama `0.40.23` + **`qwen2.5:1.5b`** (`1.09 GiB` VRAM on RTX 3050 6GB) is installed and live.
- Everyday chat automatically routes locally in **Auto** mode with real token-by-token streaming and `keep_alive` (`"5m"` default / `"1m"` low-memory).
- Note: `allow_cloud_processing=False` is respected everywhere — private prompts never silently fall back to cloud Gemini.
