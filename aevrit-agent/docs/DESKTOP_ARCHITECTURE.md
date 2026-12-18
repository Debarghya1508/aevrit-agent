# AEVRIT 2.0 — Native Desktop Architecture

## 1. Windows Desktop Shell (`desktop/aevrit_desktop.py`)
- **UI Container**: Native Windows Edge WebView2 window via `pywebview` loading `http://127.0.0.1:8000/`.
- **Single-Instance Protection**: Acquires Windows named mutex `Global\AEVRIT_Studio_SingleInstance_v2` via `kernel32.CreateMutexW`.
- **Loopback Backend Supervisor**: `BackendSupervisor` checks `http://127.0.0.1:8000/api/health`, spawns `uvicorn backend.main:app --host 127.0.0.1 --port 8000` if not already running, waits for readiness, monitors for unexpected exits, and terminates the child process on Quit.
- **Production SPA Serving**: `backend/main.py` mounts `frontend/dist` at `/` so no separate Vite dev server terminal is required.

## 2. System Tray & Lifecycle
- **System Tray (`pystray`)**: Displays generated OBSIDIAN icon (`desktop/icon.py`) with actions: **Open AEVRIT Studio**, **Start on Windows Login** (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`), and **Quit AEVRIT**.
- **Minimize-to-Tray**: Closing the window hides it to the system tray so background intelligence and APScheduler jobs remain active; quitting via the tray icon performs graceful shutdown.

## 3. Shortcut & Signing Limitations
- `scripts/install_desktop_shortcut.py` creates `C:\Users\rikde\Desktop\AEVRIT Studio.lnk` without packaging any credentials, OAuth tokens, or SQLite databases.
- **Signing Limitation**: Runs via local Python/WebView2 without an Authenticode code-signing certificate.
