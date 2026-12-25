
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Uuid,
    func,
    ForeignKey,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from orchestrator.db.base import Base


class ExecutionEvent(Base):
    __tablename__ = "execution_events"

    __table_args__ = (
        ForeignKeyConstraint(
            ["node_execution_id", "execution_id"],
            ["node_executions.id", "node_executions.execution_id"],
            name="fk_execution_events_node_execution",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "event_type IN ("
            "'EXECUTION_CREATED', 'EXECUTION_STARTED', "
            "'EXECUTION_COMPLETED', 'EXECUTION_FAILED', "
            "'EXECUTION_CANCELLED', 'EXECUTION_TIMED_OUT', "
            "'NODE_READY', 'NODE_QUEUED', 'NODE_STARTED', "
            "'NODE_SUCCEEDED', 'NODE_FAILED', 'NODE_RETRY_SCHEDULED', "
            "'NODE_CANCELLED', 'NODE_TIMED_OUT', "
            "'COMPENSATION_STARTED', 'COMPENSATION_SUCCEEDED', "
            "'COMPENSATION_FAILED'"
            ")",
            name="ck_execution_events_event_type",
        ),
        CheckConstraint(
            "sequence_number > 0",
            name="ck_execution_events_sequence_number",
        ),
        Index(
            "ix_execution_events_execution_sequence",
            "execution_id",
            "sequence_number",
            unique=True,
        ),
        Index(
            "ix_execution_events_execution_created",
            "execution_id",
            "created_at",
        ),
        Index(
            "ix_execution_events_node",
            "node_execution_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_executions.id", ondelete="RESTRICT"),
        nullable=False,
    )

    node_execution_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    

    sequence_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    event_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    event_data: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
