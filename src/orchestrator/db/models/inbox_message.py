
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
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


class InboxMessage(Base):
    __tablename__ = "inbox_messages"

    __table_args__ = (
        UniqueConstraint(
            "consumer_name",
            "message_id",
            name="uq_inbox_messages_consumer_message",
        ),
        CheckConstraint(
            "status IN ('RECEIVED', 'PROCESSING', 'COMPLETED', 'FAILED')",
            name="ck_inbox_messages_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_inbox_messages_attempt_count",
        ),
        CheckConstraint(
            """
            (
                status = 'PROCESSING'
                AND locked_by IS NOT NULL
                AND locked_until IS NOT NULL
            )
            OR
            (
                status != 'PROCESSING'
                AND locked_by IS NULL
                AND locked_until IS NULL
            )
            """,
            name="ck_inbox_messages_lock",
        ),
        CheckConstraint(
            """
            (status = 'COMPLETED' AND completed_at IS NOT NULL)
            OR
            (status != 'COMPLETED' AND completed_at IS NULL)
            """,
            name="ck_inbox_messages_completed_time",
        ),
        Index(
            "ix_inbox_messages_processing",
            "locked_until",
            postgresql_where=text("status = 'PROCESSING'"),
        ),
        Index(
            "ix_inbox_messages_status_created",
            "status",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    message_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    consumer_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    message_type: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    payload: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="RECEIVED",
        server_default="RECEIVED",
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    locked_by: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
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
