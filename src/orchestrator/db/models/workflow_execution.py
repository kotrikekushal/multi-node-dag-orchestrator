from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    func,
    text,
    ForeignKeyConstraint,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from orchestrator.db.base import Base


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"

    __table_args__ = (
        UniqueConstraint(
            "id",
            "organization_id",
            name="uq_workflow_executions_id_organization",
        ),
        CheckConstraint(
            """
            (
            status IN ('SUCCEEDED', 'FAILED', 'CANCELLED', 'TIMED_OUT')
            AND completed_at IS NOT NULL
            )
            OR
            (
            status NOT IN ('SUCCEEDED', 'FAILED', 'CANCELLED', 'TIMED_OUT')
            AND completed_at IS NULL
            )
            """,
            name="ck_workflow_executions_terminal_time",
        ),
        ForeignKeyConstraint(
            ["workflow_id", "organization_id"],
            ["workflows.id", "workflows.organization_id"],
            name="fk_workflow_executions_workflow_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["workflow_version_id", "workflow_id"],
            ["workflow_versions.id", "workflow_versions.workflow_id"],
            name="fk_workflow_executions_version_workflow",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            """
            (idempotency_key IS NULL AND request_hash IS NULL)
            OR
            (idempotency_key IS NOT NULL AND request_hash IS NOT NULL)
            """,
            name="ck_workflow_executions_idempotency_pair",
        ),
        CheckConstraint(
            "status IN ("
            "'PENDING', 'RUNNING', 'CANCELLING', 'COMPENSATING', "
            "'SUCCEEDED', 'FAILED', 'CANCELLED', 'TIMED_OUT'"
            ")",
            name="ck_workflow_executions_status",
        ),
        CheckConstraint(
            "trigger_type IN ('MANUAL', 'API', 'SCHEDULED', 'EVENT')",
            name="ck_workflow_executions_trigger_type",
        ),
        CheckConstraint(
            "failure_policy IN "
            "('FAIL_FAST', 'CONTINUE_INDEPENDENT', 'COMPENSATE')",
            name="ck_workflow_executions_failure_policy",
        ),
        CheckConstraint(
            """
            (
                status = 'COMPENSATING'
                AND pending_terminal_status IN (
                    'FAILED', 'CANCELLED', 'TIMED_OUT'
                )
            )
            OR
            (
                status != 'COMPENSATING'
                AND pending_terminal_status IS NULL
            )
            """,
            name="ck_workflow_executions_pending_terminal_status",
        ),
        CheckConstraint(
            """
            started_at IS NULL
            OR completed_at IS NULL
            OR completed_at >= started_at
            """,
            name="ck_workflow_executions_completion_time",
        ),
        CheckConstraint(
            "deadline_at IS NULL OR deadline_at > created_at",
            name="ck_workflow_executions_deadline",
        ),
        Index(
            "ix_workflow_executions_organization_created",
            "organization_id",
            "created_at",
        ),
        Index(
            "ix_workflow_executions_workflow_created",
            "workflow_id",
            "created_at",
        ),
        Index(
            "ix_workflow_executions_version",
            "workflow_version_id",
        ),
        Index(
            "ix_workflow_executions_status_created",
            "status",
            "created_at",
        ),
        Index(
            "ix_workflow_executions_deadline",
            "deadline_at",
            postgresql_where=text(
                "deadline_at IS NOT NULL "
                "AND status IN ('PENDING', 'RUNNING', 'CANCELLING', 'COMPENSATING')"
            ),
        ),
        Index(
            "ix_workflow_executions_correlation",
            "correlation_id",
        ),
        Index(
            "uq_workflow_executions_idempotency",
            "organization_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    workflow_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    workflow_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    triggered_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
    )

    trigger_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="MANUAL",
        server_default="MANUAL",
    )

    failure_policy: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="FAIL_FAST",
        server_default="FAIL_FAST",
    )

    input_data: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    output_data: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    idempotency_key: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    request_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    correlation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        default=uuid4,
    )

    deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    cancellation_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    cancellation_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    pending_terminal_status: Mapped[str | None] = mapped_column(
        String(30),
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
