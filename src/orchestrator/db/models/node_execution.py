
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from orchestrator.db.base import Base


class NodeExecution(Base):
    __tablename__ = "node_executions"

    __table_args__ = (
        UniqueConstraint(
    "id",
    "execution_id",
    name="uq_node_executions_id_execution",
),
CheckConstraint(
    """
    (
        status IN (
            'SUCCEEDED', 'FAILED', 'CANCELLED', 'TIMED_OUT', 'SKIPPED'
        )
        AND completed_at IS NOT NULL
    )
    OR
    (
        status NOT IN (
            'SUCCEEDED', 'FAILED', 'CANCELLED', 'TIMED_OUT', 'SKIPPED'
        )
        AND completed_at IS NULL
    )
    """,
    name="ck_node_executions_terminal_time",
),
        UniqueConstraint(
            "execution_id",
            "node_id",
            name="uq_node_executions_execution_node",
        ),
        CheckConstraint(
            "status IN ("
            "'PENDING', 'READY', 'QUEUED', 'RUNNING', "
            "'RETRY_WAIT', 'SUCCEEDED', 'FAILED', "
            "'CANCELLED', 'TIMED_OUT', 'SKIPPED'"
            ")",
            name="ck_node_executions_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_node_executions_attempt_count",
        ),
        CheckConstraint(
            "max_retries >= 0",
            name="ck_node_executions_max_retries",
        ),
        CheckConstraint(
            "timeout_seconds > 0",
            name="ck_node_executions_timeout_seconds",
        ),
        CheckConstraint(
            """
            started_at IS NULL
            OR completed_at IS NULL
            OR completed_at >= started_at
            """,
            name="ck_node_executions_completion_time",
        ),
        Index(
            "ix_node_executions_execution_status",
            "execution_id",
            "status",
        ),
        Index(
            "ix_node_executions_retry",
            "next_retry_at",
            postgresql_where=text("status = 'RETRY_WAIT'"),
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

    node_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    node_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    task_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
    )

    config: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    dependencies: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )

    timeout_seconds: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    max_retries: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    input_data: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    output_data: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    error_code: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
