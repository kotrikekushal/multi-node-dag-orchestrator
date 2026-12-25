
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from orchestrator.db.base import Base


class TaskAttempt(Base):
    __tablename__ = "task_attempts"

    __table_args__ = (
        UniqueConstraint(
            "node_execution_id",
            "attempt_number",
            name="uq_task_attempts_node_attempt",
        ),
        UniqueConstraint(
            "node_execution_id",
            "fencing_token",
            name="uq_task_attempts_node_fencing_token",
        ),
        CheckConstraint(
            "status IN ("
            "'CLAIMED', 'RUNNING', 'SUCCEEDED', 'FAILED', "
            "'TIMED_OUT', 'CANCELLED', 'ABANDONED'"
            ")",
            name="ck_task_attempts_status",
        ),
        CheckConstraint(
            "attempt_number > 0",
            name="ck_task_attempts_attempt_number",
        ),
        CheckConstraint(
            "fencing_token > 0",
            name="ck_task_attempts_fencing_token",
        ),
        CheckConstraint(
            """
            (
                status IN ('CLAIMED', 'RUNNING')
                AND lease_expires_at IS NOT NULL
            )
            OR
            (
                status NOT IN ('CLAIMED', 'RUNNING')
                AND lease_expires_at IS NULL
            )
            """,
            name="ck_task_attempts_lease",
        ),
        CheckConstraint(
            """
            (
                status IN (
                    'SUCCEEDED', 'FAILED', 'TIMED_OUT',
                    'CANCELLED', 'ABANDONED'
                )
                AND completed_at IS NOT NULL
            )
            OR
            (
                status IN ('CLAIMED', 'RUNNING')
                AND completed_at IS NULL
            )
            """,
            name="ck_task_attempts_terminal_time",
        ),
        CheckConstraint(
            """
            started_at IS NULL
            OR completed_at IS NULL
            OR completed_at >= started_at
            """,
            name="ck_task_attempts_completion_time",
        ),
        Index(
            "ix_task_attempts_status_lease",
            "status",
            "lease_expires_at",
        ),
        Index(
            "ix_task_attempts_worker_started",
            "worker_instance_id",
            "started_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    node_execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("node_executions.id", ondelete="RESTRICT"),
        nullable=False,
    )

    worker_instance_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("worker_instances.id", ondelete="SET NULL"),
        nullable=True,
    )

    attempt_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    fencing_token: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="CLAIMED",
        server_default="CLAIMED",
    )

    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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
