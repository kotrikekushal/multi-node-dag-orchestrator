
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from orchestrator.schemas.workflow_definition import WorkflowDefinition


class WorkflowVersionCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    definition: WorkflowDefinition


class WorkflowVersionResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    workflow_id: UUID
    version_number: int
    definition: dict
    status: str
    created_by: UUID
    created_at: datetime
    published_at: datetime | None


class WorkflowVersionPublishResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    workflow_id: UUID
    version_number: int
    status: str
    published_at: datetime | None
