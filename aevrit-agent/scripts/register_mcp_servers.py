"""MCP server configuration template for AEVRIT.

Copy to Hermes MCP config (run `hermes mcp add ...` for each) or use the
configure script below.

Servers:
1. aevrit-gmail — Gmail OAuth (already configured via Hermes CLI)
2. aevrit-career — Career discovery, ranking, applications
3. aevrit-documents — Verified-profile document generation
4. aevrit-productivity — Flow scheduler, briefings, memory, skills
"""
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
VENV_PYTHON = REPO_ROOT / ".venv" / "Scripts" / "python.exe"


def add_server(name: str, module: str, cwd: str | None = None) -> bool:
    """Add an MCP server via Hermes CLI."""
    cmd = [
        str(VENV_PYTHON),
        "-m", "mcp_servers." + module,
    ]
    # Hermes CLI expects: hermes mcp add <name> -- <command> <args...>
    # For stdio servers, we pass the python -m module command
    full_cmd = [
        "hermes", "mcp", "add", name,
        "--", str(VENV_PYTHON), "-m", "mcp_servers." + module,
    ]
    if cwd:
        full_cmd = ["hermes", "mcp", "add", name, "--cwd", cwd, "--", str(VENV_PYTHON), "-m", "mcp_servers." + module]
    try:
        subprocess.run(full_cmd, check=True, capture_output=True, text=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Failed to add {name}: {e.stderr}")
        return False


if __name__ == "__main__":
    print("AEVRIT MCP Server Registration")
    print("=" * 50)
    servers = [
        ("aevrit-career", "career_tools", str(REPO_ROOT)),
        ("aevrit-documents", "document_tools", str(REPO_ROOT)),
        ("aevrit-productivity", "productivity_tools", str(REPO_ROOT)),
    ]
    for name, module, cwd in servers:
        print(f"Adding {name}...")
        if add_server(name, module, cwd):
            print(f"  ✓ {name} registered")
        else:
            print(f"  ✗ {name} failed")
    print("\nRun `hermes mcp list` to verify.")