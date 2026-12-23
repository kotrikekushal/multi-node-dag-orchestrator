
from pydantic import BaseModel, ConfigDict, Field, model_validator

from orchestrator.schemas.workflow_node import WorkflowNode


class WorkflowDefinition(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )

    name: str = Field(
        min_length=1,
        max_length=150,
    )

    description: str | None = Field(
        default=None,
        max_length=2000,
    )

    nodes: list[WorkflowNode] = Field(
        min_length=1,
    )

    @model_validator(mode="after")
    def validate_unique_node_ids(self) -> "WorkflowDefinition":
        node_ids = [node.node_id for node in self.nodes]

        if len(node_ids) != len(set(node_ids)):
            raise ValueError("Node IDs must be unique within a workflow")

        return self

