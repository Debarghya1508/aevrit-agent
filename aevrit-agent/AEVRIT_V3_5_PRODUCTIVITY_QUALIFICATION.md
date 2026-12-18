# AEVRIT 3.5 — Autonomous Productivity Intelligence Qualification Report

**Repository**: `Debarghya1508/aevrit-agent`  
**Version**: `v3.5.0` (`main`, preserving rollback tags `v3.4.0`, `v3.3.3`–`v3.2.1`, and `backup/main-v2.1-pre-merge`)  
**Date**: 2026-12-19  
**Design System**: AEVRIT OBSIDIAN (preserved; no voice; Instagram remains removed)

---

## 1. Live Connectivity Status (**`4 / 4` Connected**)

| Platform / Runtime | Live State | Access Level | Notes |
|---|---|---|---|
| **Gmail** | **Connected** | `read_only` | Live read + local cache (`SENDS_ENABLED=False`) |
| **Google Calendar** | **Connected** | `read_only` | Live events + `.ics` (`CALENDAR_WRITES_ENABLED=False`) |
| **LinkedIn** | **Connected** | `write_permission_available` | OpenID + `w_member_social` (`PUBLISHES_ENABLED=False`) |
| **WhatsApp Business Cloud API** | **Connected (Sandbox)** | `sandbox` | `+1 555-654-0441`, `VERIFIED` (`SENDS_ENABLED=False`) |
| **Hermes Agent** | **Available** | `exe_verified_fast` | `gemini-3.5-flash-lite` (cloud gated by `allow_cloud_processing=False`) |
| **Ollama (RTX 3050 6GB)** | **Live** | `local_ollama` | `qwen2.5:1.5b` (`1.09 GiB` VRAM, `111–172 tok/s` warm) |
| **Instagram** | **Removed** | `HTTP 404` | Intentionally excluded from revised integration scope |

---

## 2. New v3.5 Capabilities (`backend/comm/intelligence.py`, `backend/main.py`)
- **`GET /api/comm/overview`**: Merges real cached Gmail + real received WhatsApp inbound messages with **8-category prioritization** (`urgent`, `important`, `academic`, `internship_career`, `networking`, `personal`, `general`, `promotional`). Zero fake counts or name-only identity merging.
- **`POST /api/comm/classify`**: Deterministic pattern classification with optional local Ollama fallback.
- **`POST /api/comm/smart-reply`**: Tone-aware reply drafting (`professional`, `concise`, `friendly`, `formal`, `academic`) powered by local `ollama:qwen2.5:1.5b` with deterministic safe fallback (`requires_human_approval=True`, `sent=False`).
- **`GET /api/briefing/evening`**: Complements `GET /api/briefing/daily` with completed/pending missions, unread alerts, important communications, opportunities, pending applications, calendar events, and recent automation failures.
- **Live Bug Caught & Fixed**: Replaced `EmailCache.snippet` with `EmailCache.summary` after live testing against `data/aevrit.db`; added seeded `EmailCache` regression coverage.

---

## 3. Live End-to-End Workflow Qualification (`http://127.0.0.1:8000`)

| Workflow | Live Evidence | Result |
|---|---|---|
| **Workflow A — Communication Intelligence** | `20` real Gmail items classified (`important=4`, `internship_career=1`, `networking=2`, `general=13`, `whatsapp_count=0`); Smart Reply generated via **`ollama:qwen2.5:1.5b`** (`178` chars, `sent=False`, `approval_req=True`) | **LIVE VERIFIED** |
| **Workflow B — Career Intelligence** | `GET /api/career/opportunities?limit=5` returned `5` ranked opportunities with expired/freshness/tech-doc guards active | **LIVE VERIFIED** |
| **Workflow C — Personal Productivity** | `GET /api/briefing/daily` → **`HTTP 200`**; `GET /api/briefing/evening` → `missions_done=4`, `pending=1`, `unread_alerts=2`, `important_comm=7`, `cal_events=0` | **LIVE VERIFIED** |

---

## 4. Regression & Build Results
- **Backend Regression Suite (`pytest tests/ -q`)**: **`183 passed, 0 failed, 0 skipped, 2 deselected, 25 warnings in 32.82s`**.
- **Seeded v3.5 Suite (`tests/unit/test_v35_productivity.py`)**: **`3/3` passed**.
- **Frontend Production Build & Lint**: `tsc -b && vite build` **`0 errors`**, `oxlint` **`0 errors, 34 warnings`**.
- **Instagram Removal Check**: `GET /api/connect/instagram/auth/status` → **`HTTP 404`**.

---

## 5. Remaining User-Dependent Limitations
1. **External Write Gates**: `SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, and `CALENDAR_WRITES_ENABLED=False` remain strictly enforced until an out-of-band human factor (WebAuthn / Windows Hello / TOTP) is enrolled.
2. **WhatsApp Inbound Webhook**: Requires a narrow HTTPS tunnel when live inbound delivery is desired (no inbound messages yet in sandbox).
3. **Standalone Installer**: Unsigned Python + Edge WebView2 launcher (`AEVRIT Studio.lnk`) remains active.
