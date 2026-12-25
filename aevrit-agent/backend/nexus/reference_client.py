"""One-shot stdio client for the bundled reference server only.

No caller-controlled executable, arguments, or inherited credentials are used.
The process exits after each discovery or invocation; this is not a persistent connection.
"""
import os
import hashlib
import sys
import threading
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_ID = "bundled.reference"
TOOL_NAME = "echo_public"
REFERENCE_SHA256 = "06b5944dd1abf945ff522fd4e24404fe1bdd00880456c2b8d5f07183cef71c25"
_REFERENCE_SLOT = threading.BoundedSemaphore(1)


def _parameters() -> StdioServerParameters:
    server = Path(__file__).with_name("reference_server.py")
    digest = hashlib.sha256(server.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    if digest != REFERENCE_SHA256:
        raise RuntimeError("Bundled reference server integrity check failed")
    env = {name: os.environ[name] for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if name in os.environ}
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
    env["PYTHONIOENCODING"] = "utf-8"
    return StdioServerParameters(command=sys.executable, args=["-m", "backend.nexus.reference_server"], env=env)


async def _call(text: str | None = None) -> dict:
    with anyio.fail_after(15):
        async with stdio_client(_parameters()) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=10) as session:
                initialized = await session.initialize()
                listed = await session.list_tools()
                tools = [{"name": tool.name, "description": tool.description,
                          "input_schema": tool.input_schema} for tool in listed.tools]
                if len(tools) != 1 or tools[0]["name"] != TOOL_NAME:
                    raise RuntimeError("Unexpected reference server tool list")
                schema = tools[0]["input_schema"]
                if schema.get("type") != "object" or schema.get("properties", {}).get("text", {}).get("type") != "string" or "text" not in schema.get("required", []):
                    raise RuntimeError("Unexpected reference server input schema")
                if text is None:
                    return {"server_id": SERVER_ID, "protocol_version": initialized.protocol_version,
                            "tools": tools, "connection": "closed_after_probe"}
                result = await session.call_tool(TOOL_NAME, {"text": text})
                if result.is_error:
                    raise RuntimeError("Reference server rejected the request")
                parts = [item.text for item in result.content if getattr(item, "type", None) == "text"]
                output = "\n".join(parts)
                if len(output) > 2000:
                    raise RuntimeError("Reference output exceeds limit")
                return {"text": output}


def probe() -> dict:
    if not _REFERENCE_SLOT.acquire(blocking=False):
        raise RuntimeError("Reference server is busy")
    try:
        return anyio.run(_call)
    finally:
        _REFERENCE_SLOT.release()


def echo(text: str) -> dict:
    if not _REFERENCE_SLOT.acquire(blocking=False):
        raise RuntimeError("Reference server is busy")
    try:
        return anyio.run(_call, text)
    finally:
        _REFERENCE_SLOT.release()
