
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from orchestrator.db.base import Base


class WorkerInstance(Base):
    __tablename__ = "worker_instances"

    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'DRAINING', 'UNHEALTHY', 'STOPPED')",
            name="ck_worker_instances_status",
        ),
        CheckConstraint(
            "max_concurrency > 0",
            name="ck_worker_instances_max_concurrency",
        ),
        CheckConstraint(
            "active_tasks >= 0",
            name="ck_worker_instances_active_tasks",
        ),
        CheckConstraint(
            "active_tasks <= max_concurrency",
            name="ck_worker_instances_capacity",
        ),
        CheckConstraint(
            """
            stopped_at IS NULL
            OR stopped_at >= started_at
            """,
            name="ck_worker_instances_stopped_time",
        ),
        Index(
            "ix_worker_instances_status_heartbeat",
            "status",
            "last_heartbeat_at",
        ),
        Index(
            "ix_worker_instances_hostname",
            "hostname",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    worker_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    instance_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
    )

    hostname: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="ACTIVE",
        server_default="ACTIVE",
    )

    max_concurrency: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    active_tasks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    capabilities: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    metadata_json: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    stopped_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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
