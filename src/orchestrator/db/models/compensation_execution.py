
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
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


class CompensationExecution(Base):
    __tablename__ = "compensation_executions"

    __table_args__ = (
        ForeignKeyConstraint(
    ["node_execution_id", "execution_id"],
    ["node_executions.id", "node_executions.execution_id"],
    name="fk_compensation_executions_node_execution",
    ondelete="RESTRICT",
),
UniqueConstraint(
    "execution_id",
    "sequence_number",
    name="uq_compensation_executions_execution_sequence",
),

CheckConstraint(
    """
    (
        status IN ('SUCCEEDED', 'FAILED', 'SKIPPED')
        AND completed_at IS NOT NULL
    )
    OR
    (
        status NOT IN ('SUCCEEDED', 'FAILED', 'SKIPPED')
        AND completed_at IS NULL
    )
    """,
    name="ck_compensation_executions_terminal_time",
),
        CheckConstraint(
            "status IN ("
            "'PENDING', 'RUNNING', 'SUCCEEDED', "
            "'FAILED', 'RETRY_WAIT', 'SKIPPED'"
            ")",
            name="ck_compensation_executions_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_compensation_executions_attempt_count",
        ),
        CheckConstraint(
            "max_retries >= 0",
            name="ck_compensation_executions_max_retries",
        ),
        CheckConstraint(
            "sequence_number > 0",
            name="ck_compensation_executions_sequence",
        ),
        CheckConstraint(
            """
            started_at IS NULL
            OR completed_at IS NULL
            OR completed_at >= started_at
            """,
            name="ck_compensation_executions_completion_time",
        ),
        Index(
            "ix_compensation_executions_execution_status",
            "execution_id",
            "status",
        ),
        Index(
            "ix_compensation_executions_retry",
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
        nullable=False,
    )

    node_execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    compensation_key: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    sequence_number: Mapped[int] = mapped_column(
        Integer,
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

    input_data: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    output_data: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    max_retries: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        server_default="3",
    )

    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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
