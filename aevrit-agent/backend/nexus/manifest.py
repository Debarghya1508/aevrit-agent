"""Declarative plugin manifest validation only; this module cannot install or execute plugins."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

IDENTIFIER = r"^[a-z][a-z0-9_-]{1,63}$"
VERSION = r"^\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?$"


class PluginTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=IDENTIFIER)
    description: str = Field(min_length=1, max_length=500)
    input_schema: dict
    output_schema: dict
    side_effect: Literal["read_only", "local_write", "external_write", "restricted", "administrative"]
    permissions: list[str] = Field(default_factory=list, max_length=30)


class PluginManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=IDENTIFIER)
    name: str = Field(min_length=1, max_length=100)
    author: str = Field(min_length=1, max_length=100)
    version: str = Field(pattern=VERSION)
    description: str = Field(min_length=1, max_length=1000)
    tools: list[PluginTool] = Field(min_length=1, max_length=30)
    dependencies: list[str] = Field(default_factory=list, max_length=30)
    config_schema: dict = Field(default_factory=dict)
    required_permissions: list[str] = Field(default_factory=list, max_length=30)
    data_access: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def unique_tools(self):
        ids = [tool.id for tool in self.tools]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate tool ID")
        return self
