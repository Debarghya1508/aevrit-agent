"""Local OAuth callback listener for Instagram / LinkedIn connection flows.

Runs a loopback-only HTTP server on 127.0.0.1:8766 that:
1. Receives the provider redirect (``http://localhost:8766/callback?code=...&state=...``).
2. Forwards the ``code``/``state`` to the AEVRIT backend exchange endpoint.
3. Renders a success/failure page and shuts down after the first callback.

This avoids the user pasting credentials or authorization codes into chat.
"""
from __future__ import annotations

import http.server
import json
import threading
import time
import urllib.parse
import urllib.request

import http.server
import json
import threading
import urllib.parse
import urllib.request


def run_oauth_listener(
    provider: str,
    backend_base: str = "http://127.0.0.1:8000",
    port: int = 8766,
    timeout_seconds: int = 300,
) -> dict:
    """Block until the OAuth redirect arrives; returns the exchange result.

    The listener exits after the *first* callback — success or failure —
    because the provider interaction is over in both cases.
    """
    result: dict = {"completed": False}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (BaseHTTPRequestHandler API)
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            code = (qs.get("code") or [""])[0]
            state = (qs.get("state") or [""])[0]
            error = (qs.get("error") or [""])[0]
            if error or not code or not state:
                msg = f"<h2>OAuth cancelled or incomplete</h2><pre>{error or self.path}</pre>"
                result.update({"completed": False, "error": error or "missing code/state"})
            else:
                endpoint = f"{backend_base}/api/connect/{provider}/auth/callback"
                req = urllib.request.Request(
                    endpoint,
                    data=json.dumps({"code": code, "state": state}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        body = resp.read().decode("utf-8")
                    msg = "<h2>Connection successful!</h2><p>You can close this tab and return to AEVRIT Studio.</p>"
                    result.update({"completed": True, "exchange": json.loads(body)})
                except Exception as exc:  # noqa: BLE001
                    msg = f"<h2>Token exchange failed</h2><pre>{exc}</pre>"
                    result.update({"completed": False, "error": str(exc)})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(msg.encode("utf-8"))
            done.set()
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *args):  # silence per-request logging
            pass

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 1
    deadline = time.time() + timeout_seconds
    while not done.is_set() and time.time() < deadline:
        server.handle_request()
    return result





