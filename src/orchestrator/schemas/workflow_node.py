
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class WorkflowNode(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )

    node_id: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )

    name: str = Field(
        min_length=1,
        max_length=150,
    )

    task_type: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]*$",
    )

    config: dict[str, Any] = Field(
        default_factory=dict,
    )

    dependencies: list[str] = Field(
        default_factory=list,
    )

    timeout_seconds: int = Field(
        default=300,
        ge=1,
        le=86400,
    )

    max_retries: int = Field(
        default=3,
        ge=0,
        le=20,
    )

    @field_validator("dependencies")
    @classmethod
    def validate_dependencies(cls, dependencies: list[str]) -> list[str]:
        if len(dependencies) != len(set(dependencies)):
            raise ValueError("Duplicate dependencies are not allowed")

        for dependency in dependencies:
            if not dependency or not dependency.strip():
                raise ValueError("Dependency IDs cannot be empty")

        return dependencies

    @field_validator("config")
    @classmethod
    def validate_config(cls, config: dict[str, Any]) -> dict[str, Any]:
        if not config:
            return config

        return config
