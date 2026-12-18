"""Pydantic schemas for structured CognitivePlan proposals and deterministic validation."""
from typing import Literal
from pydantic import BaseModel, Field


class ExecutionBudget(BaseModel):
    max_steps: int = Field(default=10, ge=1, le=20)
    max_runtime_seconds: int = Field(default=180, ge=10, le=600)
    max_tool_calls: int = Field(default=20, ge=1, le=40)


class CognitiveTask(BaseModel):
    step_key: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(min_length=3, max_length=1000)
    depends_on: list[str] = Field(default_factory=list)
    assigned_agent: Literal["prime", "career", "comm", "research", "flow", "watch", "knowledge"] = "research"
    required_tools: list[str] = Field(min_length=1, max_length=5)
    expected_artifacts: list[str] = Field(default_factory=list)
    completion_criteria: str = Field(min_length=3, max_length=500)
    idempotent: bool = True
    requires_authorization: bool = False
    estimated_seconds: int = Field(default=15, ge=1, le=300)


class CognitivePlan(BaseModel):
    objective: str = Field(min_length=3, max_length=2000)
    intent_summary: str = Field(min_length=3, max_length=1000)
    constraints: list[str] = Field(default_factory=list)
    planning_mode: Literal["dynamic_llm", "deterministic_template"] = "dynamic_llm"
    tasks: list[CognitiveTask] = Field(min_length=1, max_length=15)
    expected_artifacts: list[str] = Field(default_factory=list)
    completion_criteria: list[str] = Field(default_factory=list)
    authorization_requirements: list[str] = Field(default_factory=list)
    execution_budget: ExecutionBudget = Field(default_factory=ExecutionBudget)
