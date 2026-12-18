# AEVRIT 3.4 — Live Communication & Social Intelligence Report

**Repository**: `Debarghya1508/aevrit-agent`  
**Version**: `v3.4.0` (`main`, preserving rollback tags `v3.3.3`–`v3.2.1` and `backup/main-v2.1-pre-merge`)  
**Date**: 2026-12-18  

---

## 1. Platform Capability & Live Status Matrix

| Platform | Live Connection State | Actual Access Level | Supported Actions | Restricted / Blocked Actions | Remaining External Blocker |
|---|---|---|---|---|---|
| **Gmail** | **Connected** | `read_only` | List, thread, search, classify, local draft, Gmail draft | `send_email` (`SENDS_ENABLED=False`) | Out-of-band human auth (WebAuthn/TOTP) |
| **Google Calendar** | **Connected** | `read_only` | List events, reminders, drafts, `.ics` export | `create_event` (`CALENDAR_WRITES_ENABLED=False`) | Out-of-band human auth + write scope |
| **LinkedIn** | **Connected** | `read_only` / `write_permission_available` | Profile, `member_urn`, scope check (`w_member_social`), JD analysis, drafts, history | Job scraping, InMail, connection automation; `publish_post` (`PUBLISHES_ENABLED=False`) | Out-of-band human auth |
| **WhatsApp Business Cloud API** | **Companion-only** | `companion_only` | Webhook verify, HMAC signature check, multi-type parsing (`text`/`image`/`audio`/`document`/`statuses`), dedup store, grouped conversations, local drafts | Personal history import, unofficial bridges, `send_message` (`SENDS_ENABLED=False`) | Meta Business Portfolio + WABA + Phone Number ID + System User token |
| **Instagram Graph API** | **Companion-only** | `companion_only` | OAuth Login URL/state flow, `/me/media` retrieval (when authorized), content calendar, caption drafts | Personal account API, unrestricted DM scraping, `publish_media` (`PUBLISHES_ENABLED=False`) | IG Business/Creator account + Meta App Review |

---

## 2. Implemented Upgrades (`v3.4.0`)
- **Unified Capability Registry** (`backend/integrations/connect/registry.py`, `GET /api/connect/capabilities`) distinguishing connection state, access level, actual scopes, write gates, and blockers.
- **Unified Communication Centre Summary** (`GET /api/connect/hub/summary`) returning real capability states and real local DB counts (zero fake unread counters).
- **WhatsApp Cloud API Multi-Type Webhook & Conversations** (`backend/integrations/connect/social.py`, `GET /api/connect/whatsapp/conversations`, `GET /api/connect/whatsapp/conversations/{wa_from}/messages`): Parses `text`, `image`, `audio`, `document`, `video`, and `statuses` (`sent`/`delivered`/`read`/`failed`), persists deduplicated messages, and groups real conversations by sender.
- **Instagram Login Media Retrieval** (`instagram_list_media()`, `GET /api/connect/instagram/media`): Uses official `graph.instagram.com/v23.0/me/media` and returns honest `authorized: false` when unconfigured.
- **LinkedIn Token & Scope Telemetry**: `linkedin_connection_status()` now surfaces `member_urn`, `scopes`, `has_publish_scope`, and `api_version` (`202610`) without exposing secrets.

---

## 3. Qualification & Verification
- **New Tests**: `tests/unit/test_social_v34.py` (`3/3` passed).
- **Full Backend Regression (`pytest tests/ -q`)**: **`180 passed, 0 failed, 0 skipped, 2 deselected, 25 warnings in 13.19s`**.
- **Frontend Build & Lint**: `tsc -b && vite build` **`0 errors`**, `oxlint` **`0 errors, 34 warnings`**.
- **External Write Gates**: `SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, and `CALENDAR_WRITES_ENABLED=False` remain strictly enforced.
- **User Setup Steps**: See [docs/USER_SETUP_GUIDE.md](docs/USER_SETUP_GUIDE.md).
