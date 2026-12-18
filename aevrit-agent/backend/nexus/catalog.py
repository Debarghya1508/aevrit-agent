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


class NumberOutput(BaseModel):
    result: float


class TimeOutput(BaseModel):
    datetime: str
    zone: str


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
        return [{**tool, "enabled": (row.enabled if (row := session.get(NexusToolState, tool_id)) else True)}
                for tool_id, tool in TOOLS.items()]


def set_enabled(tool_id: str, enabled: bool) -> dict:
    if tool_id not in TOOLS:
        raise ValueError("Unknown or unavailable tool")
    with _STATE_LOCK, session_scope() as session:
        state = session.get(NexusToolState, tool_id)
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
            enabled = state is None or state.enabled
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
