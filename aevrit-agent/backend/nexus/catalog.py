"""Small safe catalog; no external servers, plugins, or arbitrary code execution."""
import ast
from datetime import datetime, timezone
import math
import operator
import threading
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.database.models import ActivityLog, NexusToolState
from backend.database.session import session_scope


class CalculateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expression: str = Field(min_length=1, max_length=120)


class TimeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    zone: Literal["utc", "local"] = "local"


class EchoInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(max_length=500)


class NumberOutput(BaseModel):
    result: float


class TimeOutput(BaseModel):
    datetime: str
    zone: str


class EchoOutput(BaseModel):
    text: str = Field(max_length=2000)


TOOLS = {
    "builtin.calculator": {
        "id": "builtin.calculator", "name": "Calculator", "description": "Evaluate bounded arithmetic expressions.",
        "version": "1.0.0", "provider": "AEVRIT", "input_schema": CalculateInput.model_json_schema(),
        "output_schema": NumberOutput.model_json_schema(), "permissions": [], "sensitivity": "public",
        "timeout_seconds": 1, "side_effect": "read_only", "availability": "available", "approval_required": False,
    },
    "builtin.datetime": {
        "id": "builtin.datetime", "name": "Date and time", "description": "Read the current local time or UTC.",
        "version": "1.0.0", "provider": "AEVRIT", "input_schema": TimeInput.model_json_schema(),
        "output_schema": TimeOutput.model_json_schema(), "permissions": [], "sensitivity": "public",
        "timeout_seconds": 1, "side_effect": "read_only", "availability": "available", "approval_required": False,
    },
    "mcp.reference.echo": {
        "id": "mcp.reference.echo", "name": "Reference echo", "description": "Echo a short public test string via the bundled MCP stdio server.",
        "version": "1.0.0", "provider": "bundled.reference", "input_schema": EchoInput.model_json_schema(),
        "output_schema": EchoOutput.model_json_schema(), "permissions": [], "sensitivity": "public",
        "timeout_seconds": 15, "side_effect": "read_only", "availability": "available", "approval_required": False,
    },
}

_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_STATE_LOCK = threading.RLock()


def calculate(expression: str) -> float:
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError("Invalid arithmetic expression") from exc
    if len(list(ast.walk(tree))) > 50:
        raise ValueError("Expression is too complex")

    def evaluate(node, depth=0):
        if depth > 15:
            raise ValueError("Expression is too deep")
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = node.value
        elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            value = _BINARY[type(node.op)](evaluate(node.left, depth + 1), evaluate(node.right, depth + 1))
        elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            value = _UNARY[type(node.op)](evaluate(node.operand, depth + 1))
        else:
            raise ValueError("Only addition, subtraction, multiplication and division are supported")
        if abs(value) > 1e15 or not math.isfinite(value):
            raise ValueError("Result exceeds numeric limit")
        return value

    try:
        return float(evaluate(tree.body))
    except (ZeroDivisionError, OverflowError) as exc:
        raise ValueError("Invalid arithmetic operation") from exc


def list_tools() -> list[dict]:
    with _STATE_LOCK, session_scope() as session:
        result = []
        for tool_id, tool in TOOLS.items():
            row = session.get(NexusToolState, tool_id)
            if tool_id == "mcp.reference.echo" and row is None:
                continue
            result.append({**tool, "enabled": row.enabled if row else True,
                           "provider_type": "mcp_stdio" if tool_id.startswith("mcp.") else "native_python",
                           "retry_policy": "none", "idempotency": "read_only",
                           "registration_provenance": "bundled_reviewed", "compatibility": {"schema_version": 1}})
        return result


def register_reference() -> dict:
    """Probe the fixed bundled server before making its one supported tool available."""
    from backend.nexus.reference_client import probe
    result = probe()
    with _STATE_LOCK, session_scope() as session:
        existing = session.get(NexusToolState, "mcp.reference.echo")
        if existing is None:
            session.add(NexusToolState(tool_id="mcp.reference.echo", enabled=True))
        session.add(ActivityLog(module="nexus", event="server_probe", detail={
            "server_id": "bundled.reference", "status": "success"}))
    return result


def set_enabled(tool_id: str, enabled: bool) -> dict:
    if tool_id not in TOOLS:
        raise ValueError("Unknown or unavailable tool")
    with _STATE_LOCK, session_scope() as session:
        state = session.get(NexusToolState, tool_id)
        if tool_id == "mcp.reference.echo" and state is None:
            raise ValueError("Reference server has not been registered")
        if state is None:
            state = NexusToolState(tool_id=tool_id, enabled=enabled)
            session.add(state)
        else:
            state.enabled = enabled
        session.add(ActivityLog(module="nexus", event="tool_state", detail={"tool_id": tool_id, "enabled": enabled}))
    return {"tool_id": tool_id, "enabled": enabled}


def execute_builtin(tool_id: str, arguments: dict) -> dict:
    """Execute only the two fixed public read-only handlers; never trust a caller's agent ID."""
    with _STATE_LOCK:
        if tool_id not in TOOLS:
            raise ValueError("Unknown or unavailable tool")
        with session_scope() as session:
            state = session.get(NexusToolState, tool_id)
            enabled = (state is not None and state.enabled) if tool_id == "mcp.reference.echo" else (state is None or state.enabled)
        if not enabled:
            with session_scope() as session:
                session.add(ActivityLog(module="nexus", event="tool_test", detail={
                    "tool_id": tool_id, "status": "denied", "duration_ms": 0,
                }))
            raise PermissionError("Tool is disabled")
        return _execute_enabled(tool_id, arguments)


def _execute_enabled(tool_id: str, arguments: dict) -> dict:
    start = time.perf_counter()
    outcome = "failed"
    try:
        if tool_id == "builtin.calculator":
            req = CalculateInput.model_validate(arguments)
            output = NumberOutput(result=calculate(req.expression)).model_dump()
        elif tool_id == "builtin.datetime":
            req = TimeInput.model_validate(arguments)
            now = datetime.now(timezone.utc) if req.zone == "utc" else datetime.now().astimezone()
            output = TimeOutput(datetime=now.isoformat(), zone=req.zone).model_dump()
        elif tool_id == "mcp.reference.echo":
            from backend.nexus.reference_client import echo
            req = EchoInput.model_validate(arguments)
            output = EchoOutput.model_validate(echo(req.text)).model_dump()
        else:
            raise ValueError("Unknown or unavailable tool")
        outcome = "success"
        return {"tool_id": tool_id, "output": output}
    except ValidationError as exc:
        raise ValueError("Invalid tool arguments") from exc
    finally:
        # No input or result content is recorded; this is not agent authentication.
        if tool_id in TOOLS:
            with session_scope() as session:
                session.add(ActivityLog(module="nexus", event="tool_test", detail={
                    "tool_id": tool_id, "status": outcome,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                }))
