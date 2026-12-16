"""One-off: reproduce the Hermes MCP spawn environment to see the tool error.

Hermes spawns the server from its own gateway process, likely without our repo
on sys.path. The `mcp add` probe worked because hermes CLI ran with cwd = repo
root. Reproduce: spawn from a different cwd without PYTHONPATH.
"""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(r"C:\Users\rikde\Desktop\AEVRIT Agent\aevrit-agent")
PY = REPO / ".venv" / "Scripts" / "python.exe"

CMD = [str(PY), "-m", "mcp_servers.gmail_tools.server"]

def probe(cwd: Path, env_extra: dict | None = None) -> str:
    import os
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    p = subprocess.Popen(CMD, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env)
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                       "clientInfo": {"name": "probe", "version": "1.0"}}}
    out, err = p.communicate(json.dumps(init) + "\n", timeout=30)
    return (out or "")[:200] + " |STDERR| " + (err or "")[-400:]

print("== cwd=repo root ==")
print(probe(REPO))
print("\n== cwd=HOME (like hermes gateway) ==")
print(probe(Path.home()))
print("\n== cwd=HOME + PYTHONPATH=repo ==")
print(probe(Path.home(), {"PYTHONPATH": str(REPO)}))
