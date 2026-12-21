"""Small, user-started desktop scope; no caller-supplied paths or commands."""
import threading
import time
import webbrowser
import os
import subprocess
from pathlib import Path
from urllib.parse import quote_plus


class DesktopAssistant:
    def __init__(self, opener=None, clock=None, launcher=None, picker=None, file_opener=None):
        self._open = opener or webbrowser.open
        self._clock = clock or time.monotonic
        self._launch = launcher or self._launch_windows_app
        self._picker = picker
        self._open_file = file_opener or self._open_windows_file
        self._expires = 0.0
        self._lock = threading.Lock()
        self._stopped = threading.Event()
        self._stopped.set()
        self._activity = []

    @staticmethod
    def _open_windows_file(path):
        if os.name != 'nt':
            return False
        os.startfile(str(path))
        return True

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

    def _result(self, action, status, reason=None):
        self._activity.append({"action": action, "status": status})
        self._activity = self._activity[-20:]
        return {"status": status, **({"reason": reason} if reason else {})}

    def assistance_action(self, action, query=""):
        with self._lock:
            if self._stopped.is_set() or self._clock() >= self._expires:
                return {"status": "blocked", "reason": "Session inactive or expired."}
            app_action = action in ("calculator", "notepad") and query == ""
            picker_action = action in ("select_file", "select_folder") and query == ""
            if app_action or picker_action:
                url = None
            elif action == "linkedin" and query == "":
                url = "https://www.linkedin.com/"
            elif action == "search" and isinstance(query, str) and 1 <= len(query.strip()) <= 120 and not any(ord(c) < 32 for c in query):
                url = "https://www.google.com/search?q=" + quote_plus(query.strip())
            else:
                return {"status": "blocked", "reason": "Unsupported action or invalid input."}
            try:
                if picker_action:
                    if self._picker is None:
                        return self._result(action, "unavailable", "Native picker is unavailable.")
                    selected = self._picker(action)
                    if not selected:
                        return self._result(action, "cancelled", "Nothing selected.")
                    if self._stopped.is_set() or self._clock() >= self._expires:
                        return self._result(action, "blocked", "Session stopped or expired.")
                    path = Path(selected)
                    allowed = {'.txt', '.md', '.pdf', '.docx', '.xlsx', '.pptx', '.png', '.jpg', '.jpeg'}
                    if (action == 'select_file' and (not path.is_file() or path.suffix.lower() not in allowed)) or (action == 'select_folder' and not path.is_dir()):
                        return self._result(action, "blocked", "Selected item is not a supported file or folder.")
                    opened = bool(self._open_file(path))
                else:
                    opened = bool(self._launch(action) if app_action else self._open(url))
            except Exception:
                opened = False
            status = "opened" if opened else "unavailable"
            return self._result(action, status)
