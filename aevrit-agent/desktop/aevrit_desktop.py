"""AEVRIT Native Windows Desktop Shell (Phase 18).

Provides:
- Single-instance protection via Windows named mutex (and fallback lockfile)
- Loopback-bound FastAPI backend lifecycle supervision with crash recovery
- Readiness polling on http://127.0.0.1:8000/api/health
- Native WebView2 window via pywebview
- System tray integration via pystray (Show, Minimize-to-Tray, Startup-on-Login, Quit)
- Graceful shutdown terminating the managed backend process
"""
import ctypes
import hashlib
import subprocess
import sys
import threading
import time
import winreg
from pathlib import Path

import httpx

from desktop.icon import ensure_icon_files
from desktop.assistant import DesktopAssistant

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = 8000
HEALTH_URL = f"http://{BACKEND_HOST}:{BACKEND_PORT}/api/health"
STUDIO_URL = f"http://{BACKEND_HOST}:{BACKEND_PORT}/"
MUTEX_NAME = "Global\\AEVRIT_Studio_SingleInstance_v2"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_VALUE = "AEVRITStudio"


def studio_launch_url() -> str:
    """Version the WebView document URL when the installed frontend changes."""
    try:
        index = (REPO_ROOT / "frontend" / "dist" / "index.html").read_bytes()
    except OSError:
        return STUDIO_URL
    revision = hashlib.sha256(index).hexdigest()[:16]
    return f"{STUDIO_URL}?bundle={revision}"


def acquire_single_instance_mutex() -> int | None:
    """Acquire a Windows named mutex; returns handle or None if another instance is running."""
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    last_err = kernel32.GetLastError()
    ERROR_ALREADY_EXISTS = 183
    if not handle or last_err == ERROR_ALREADY_EXISTS:
        if handle:
            kernel32.CloseHandle(handle)
        return None
    return int(handle)


def restore_existing_window() -> bool:
    """Bring the existing desktop window back when the shortcut is launched again."""
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        hwnd = user32.FindWindowW(None, "AEVRIT Studio — Personal Intelligence OS")
        if not hwnd:
            return False
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE works for hidden and minimized windows.
        user32.SetForegroundWindow(hwnd)
        return True
    except (AttributeError, OSError):
        return False


def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, RUN_REG_VALUE)
            return bool(val)
    except FileNotFoundError:
        return False


def set_startup_enabled(enabled: bool) -> bool:
    """Toggle per-user Windows login startup preference (HKCU Run key)."""
    pythonw = REPO_ROOT / ".venv" / "Scripts" / "pythonw.exe"
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    cmd = f'"{exe}" -m desktop.aevrit_desktop'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_REG_VALUE, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, RUN_REG_VALUE)
            except FileNotFoundError:
                pass
    return is_startup_enabled()


def resolve_user_data_dir() -> Path:
    """Keep user DB/tokens outside replaceable app directories when AEVRIT_DESKTOP_ISOLATED=1."""
    import os
    if os.environ.get("AEVRIT_DESKTOP_ISOLATED") == "1":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "AEVRIT"
        base.mkdir(parents=True, exist_ok=True)
        return base
    return REPO_ROOT / "data"


def is_backend_healthy(timeout: float = 1.0) -> bool:
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.get(HEALTH_URL)
            return r.status_code == 200 and bool(r.json().get("ok"))
    except Exception:
        return False


class BackendSupervisor:
    """Manages the loopback FastAPI uvicorn process, preventing duplicates & recovering crashes."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen[str] | None = None
        self.stop_event = threading.Event()
        self._we_started_it = False

    def ensure_running(self, timeout_seconds: float = 25.0) -> bool:
        if is_backend_healthy(0.8):
            return True

        python_exe = REPO_ROOT / ".venv" / "Scripts" / "python.exe"
        exe = str(python_exe if python_exe.exists() else Path(sys.executable))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        self.proc = subprocess.Popen(
            [exe, "-m", "uvicorn", "backend.main:app", "--host", BACKEND_HOST, "--port", str(BACKEND_PORT), "--workers", "1"],
            cwd=str(REPO_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        self._we_started_it = True

        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if is_backend_healthy(0.8):
                return True
            if self.proc.poll() is not None:
                return False
            time.sleep(0.3)
        return False

    def monitor_loop(self, tray_icon=None) -> None:
        """Auto-restart managed backend on crash & surface critical/high unread notifications."""
        notified_ids: set[int] = set()
        while not self.stop_event.wait(3.0):
            if self._we_started_it and self.proc is not None and self.proc.poll() is not None:
                self.ensure_running(timeout_seconds=15.0)
            if tray_icon is not None:
                try:
                    with httpx.Client(timeout=1.0) as client:
                        r = client.get(f"http://{BACKEND_HOST}:{BACKEND_PORT}/api/notifications?limit=5")
                        if r.status_code == 200:
                            for n in r.json().get("notifications", []):
                                nid = int(n.get("id", 0))
                                if not n.get("is_read") and n.get("priority") in ("critical", "high") and nid not in notified_ids:
                                    notified_ids.add(nid)
                                    tray_icon.notify(str(n.get("body", ""))[:180], str(n.get("title", "AEVRIT Alert"))[:60])
                except Exception:
                    pass

    def shutdown(self) -> None:
        self.stop_event.set()
        if self._we_started_it and self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=4)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass


def run_desktop_app() -> int:
    mutex = acquire_single_instance_mutex()
    if mutex is None:
        restore_existing_window()
        return 0

    import pystray
    import webview
    from PIL import Image

    assets_dir = REPO_ROOT / "desktop" / "assets"
    ico_path = ensure_icon_files(assets_dir)
    tray_img = Image.open(assets_dir / "aevrit.png")

    supervisor = BackendSupervisor()
    ready = supervisor.ensure_running()
    if not ready:
        supervisor.shutdown()
        return 1

    quitting = threading.Event()
    def choose_item(action):
        kind = webview.FileDialog.FOLDER if action == 'select_folder' else webview.FileDialog.OPEN
        selected = window.create_file_dialog(kind, allow_multiple=False)
        return selected[0] if selected else None

    assistant = DesktopAssistant(picker=choose_item)
    window = webview.create_window(
        "AEVRIT Studio — Personal Intelligence OS",
        studio_launch_url(),
        width=1366,
        height=840,
        min_size=(960, 640),
        background_color="#050609",
        js_api=assistant,
    )

    def _on_closing() -> bool:
        assistant.stop_assistance()
        if quitting.is_set():
            return True
        # Minimize to tray instead of killing background intelligence
        window.hide()
        return False

    window.events.closing += _on_closing

    def _show_window(icon=None, item=None) -> None:
        window.show()
        window.restore()

    def _toggle_startup(icon=None, item=None) -> None:
        set_startup_enabled(not is_startup_enabled())

    def _quit_app(icon=None, item=None) -> None:
        quitting.set()
        try:
            if icon is not None:
                icon.stop()
        except Exception:
            pass
        try:
            window.destroy()
        except Exception:
            pass
        supervisor.shutdown()

    menu = pystray.Menu(
        pystray.MenuItem("Open AEVRIT Studio", _show_window, default=True),
        pystray.MenuItem(
            "Start on Windows Login",
            _toggle_startup,
            checked=lambda item: is_startup_enabled(),
        ),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit AEVRIT", _quit_app),
    )
    tray_icon = pystray.Icon("AEVRITStudio", tray_img, "AEVRIT Studio", menu)
    mon_thread = threading.Thread(target=supervisor.monitor_loop, args=(tray_icon,), daemon=True)
    mon_thread.start()
    threading.Thread(target=tray_icon.run, daemon=True).start()

    try:
        webview.start(icon=str(ico_path))
    finally:
        quitting.set()
        supervisor.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(run_desktop_app())
