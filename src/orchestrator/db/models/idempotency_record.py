
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from orchestrator.db.base import Base


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    __table_args__ = (
        ForeignKeyConstraint(
            ["execution_id", "organization_id"],
            [
                "workflow_executions.id",
                "workflow_executions.organization_id",
            ],
            name="fk_idempotency_records_execution_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["node_execution_id", "execution_id"],
            [
                "node_executions.id",
                "node_executions.execution_id",
            ],
            name="fk_idempotency_records_node_execution",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_idempotency_records_organization_key",
        ),
        CheckConstraint(
            "status IN ('PROCESSING', 'COMPLETED', 'FAILED')",
            name="ck_idempotency_records_status",
        ),
        CheckConstraint(
            """
            (
                status IN ('COMPLETED', 'FAILED')
                AND completed_at IS NOT NULL
            )
            OR
            (
                status = 'PROCESSING'
                AND completed_at IS NULL
            )
            """,
            name="ck_idempotency_records_completed_time",
        ),
        Index(
            "ix_idempotency_records_execution",
            "execution_id",
        ),
        Index(
            "ix_idempotency_records_status_created",
            "status",
            "created_at",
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

    execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    node_execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    request_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PROCESSING",
        server_default="PROCESSING",
    )

    result_data: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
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
