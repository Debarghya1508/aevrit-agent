"""Small, user-started desktop browser scope; no arbitrary URLs or commands."""
import threading
import time
import webbrowser
import os
import subprocess
from urllib.parse import quote_plus


class DesktopAssistant:
    def __init__(self, opener=None, clock=None, launcher=None):
        self._open = opener or webbrowser.open
        self._clock = clock or time.monotonic
        self._launch = launcher or self._launch_windows_app
        self._expires = 0.0
        self._lock = threading.Lock()
        self._stopped = threading.Event()
        self._stopped.set()
        self._activity = []

    @staticmethod
    def _launch_windows_app(name):
        if os.name != 'nt':
            return False
        executable = {'calculator': 'calc.exe', 'notepad': 'notepad.exe'}[name]
        path = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', executable)
        subprocess.Popen([path], shell=False)
        return True

    def start_assistance(self):
        with self._lock:
            self._expires = self._clock() + 300
            self._stopped.clear()
            self._activity = []
            return {"active": True, "seconds": 300}

    def stop_assistance(self):
        self._stopped.set()
        return {"active": False}

    def assistance_status(self):
        with self._lock:
            return {"active": not self._stopped.is_set() and self._clock() < self._expires, "activity": list(self._activity)}

    def assistance_action(self, action, query=""):
        with self._lock:
            if self._stopped.is_set() or self._clock() >= self._expires:
                return {"status": "blocked", "reason": "Session inactive or expired."}
            app_action = action in ("calculator", "notepad") and query == ""
            if app_action:
                url = None
            elif action == "linkedin" and query == "":
                url = "https://www.linkedin.com/"
            elif action == "search" and isinstance(query, str) and 1 <= len(query.strip()) <= 120 and not any(ord(c) < 32 for c in query):
                url = "https://www.google.com/search?q=" + quote_plus(query.strip())
            else:
                return {"status": "blocked", "reason": "Unsupported action or invalid input."}
            try:
                opened = bool(self._launch(action) if app_action else self._open(url))
            except Exception:
                opened = False
            status = "opened" if opened else "unavailable"
            self._activity.append({"action": action, "status": status})
            self._activity = self._activity[-20:]
            return {"status": status}
