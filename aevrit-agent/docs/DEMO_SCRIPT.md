# AEVRIT — 5-Minute Synthetic Career Demo Script

**Safety Notice:** This demo uses **synthetic data only**. `SENDS_ENABLED=False` and `CALENDAR_WRITES_ENABLED=False` remain enforced — no real emails are sent and no live Google Calendar events are created. Local background jobs (`Aevrit Flow`) only run while your laptop is powered on, awake, and the backend is running.

## Setup (~1 min)

1. Start AEVRIT using the Windows launcher:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\start_aevrit.ps1
   ```
2. Open **AEVRIT Studio** at `http://localhost:5173`.

## Demo Flow (~4 min)

1. **Agent Chat (Multi-Turn Continuity — 45s)**
   - Open **Agent Chat** → **New conversation**.
   - Send: `Remember this synthetic code: DEMO-2026-LLM. Reply OK.`
   - Send follow-up: `What synthetic code did I just give you?` → Hermes recalls `DEMO-2026-LLM`.

2. **Career Autopilot & Verified-Fact Documents (90s)**
   - Open **Career** → add a synthetic listing:
     - Title: `Synthetic LLM Research Intern`
     - Company: `SynthAI Lab`
     - Description: `Seeking B.Tech CSE intern with Python, PyTorch, RAG, LLMs. Deadline: 2026-12-30.`
   - Inspect the explainable ranking & `Eligible` status (checked against verified **Memory** facts only).
   - Click **Shortlist**, then generate a tailored **Resume (.docx)** and **Cover Letter** (`v1`).

3. **Smart Inbox & Local Drafts (45s)**
   - Open **Smart Inbox** → **Prepare reply** (or **Local Drafts**) and save a synthetic follow-up draft.
   - Point out the label: `Local Draft (SQLite only)` — **not** pushed to Gmail unless explicitly clicked, and **never** auto-sent (`SENDS_ENABLED=False`).

4. **Calendar Draft, Social Companion & Flow Recovery (60s)**
   - Open **Calendar** → create an editable draft `SynthAI Interview Prep` (`Asia/Kolkata`) and note the `CALENDAR_WRITES_ENABLED=False` banner (`.ics` export available).
   - Open **Connect** → show `Companion Mode Only` status for WhatsApp/LinkedIn/Instagram and create a local WhatsApp reply draft.
   - Open **Flow** → point out the single-authority (APScheduler) and laptop-off/asleep banner, click **Run now** on `daily_summary`, and expand the JSON `Output` (`llm_invoked: false`).
