"""Loopback OAuth callback listener; credentials are exchanged by the backend."""
from __future__ import annotations

import html
import http.server
import json
import threading
import time
import urllib.parse
import urllib.request

_listener_server = None
_listener_thread = None
_listener_stop = None
_listener_result: dict = {}
_result_lock = threading.Lock()


def _start_listener_thread(provider: str, backend_base: str = "http://127.0.0.1:8000",
                           port: int = 8766, timeout_seconds: int = 300,
                           result_holder: dict | None = None) -> threading.Thread:
    """Start one bounded listener. Completion and stop both release its port."""
    global _listener_server, _listener_thread, _listener_stop
    result = result_holder if result_holder is not None else _listener_result
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            try:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                code, state = (qs.get("code") or [""])[0], (qs.get("state") or [""])[0]
                error = (qs.get("error") or [""])[0]
                if error or not code or not state:
                    outcome = {"completed": False, "error": error or "missing code/state"}
                    msg = "<h2>OAuth cancelled or incomplete</h2>"
                else:
                    req = urllib.request.Request(
                        f"{backend_base}/api/connect/{provider}/auth/callback",
                        data=json.dumps({"code": code, "state": state}).encode("utf-8"),
                        headers={"Content-Type": "application/json"}, method="POST")
                    try:
                        with urllib.request.urlopen(req, timeout=15) as resp:
                            exchange = json.loads(resp.read().decode("utf-8"))
                        outcome = {"completed": True, "exchange": exchange}
                        msg = "<h2>Connection successful!</h2><p>You can close this tab.</p>"
                    except Exception as exc:  # noqa: BLE001
                        outcome = {"completed": False, "error": str(exc)}
                        msg = f"<h2>Token exchange failed</h2><pre>{html.escape(str(exc))}</pre>"
                with _result_lock:
                    result.update(outcome)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(msg.encode("utf-8"))
            finally:
                done.set()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 0.1
    deadline = time.monotonic() + timeout_seconds
    with _result_lock:
        result.clear()
        result.update({"completed": False, "error": None})
        _listener_server, _listener_stop = server, done

    def serve() -> None:
        global _listener_server, _listener_stop, _listener_thread
        try:
            while not done.is_set() and time.monotonic() < deadline:
                server.handle_request()
            with _result_lock:
                if not done.is_set():
                    result.update({"completed": False, "error": "timeout"})
        finally:
            done.set()
            server.server_close()
            with _result_lock:
                if _listener_server is server:
                    _listener_server = _listener_stop = _listener_thread = None

    thread = threading.Thread(target=serve, daemon=True)
    with _result_lock:
        _listener_thread = thread
    thread.start()
    return thread


def start_oauth_listener(provider: str, backend_base: str = "http://127.0.0.1:8000",
                         port: int = 8766, timeout_seconds: int = 300) -> dict:
    """Block until a callback completes or the listener times out."""
    result: dict = {}
    thread = _start_listener_thread(provider, backend_base, port, timeout_seconds, result)
    thread.join()
    with _result_lock:
        return result.copy()


def run_oauth_listener(provider: str, backend_base: str = "http://127.0.0.1:8000",
                       port: int = 8766, timeout_seconds: int = 300) -> dict:
    """Compatibility alias for the original blocking API."""
    return start_oauth_listener(provider, backend_base, port, timeout_seconds)


def stop_listener() -> None:
    """Request stop without invoking HTTPServer.shutdown from a request handler."""
    with _result_lock:
        event, thread = _listener_stop, _listener_thread
        if event is not None:
            event.set()
    if thread is not None and thread is not threading.current_thread():
        thread.join()
