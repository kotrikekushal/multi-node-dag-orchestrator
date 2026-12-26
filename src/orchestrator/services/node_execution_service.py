
"""Services for managing individual node executions."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.node_execution import NodeExecution


class NodeExecutionServiceError(Exception):
    """Base exception for node execution service errors."""


class NodeExecutionNotFoundError(NodeExecutionServiceError):
    """Raised when a node execution does not exist."""


class InvalidNodeExecutionTransitionError(NodeExecutionServiceError):
    """Raised when a node status transition is not allowed."""


class NodeExecutionValidationError(NodeExecutionServiceError):
    """Raised when node execution data is invalid."""


# Allowed state transitions.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"READY", "CANCELLED", "SKIPPED"},
    "READY": {"QUEUED", "CANCELLED", "SKIPPED"},
    "QUEUED": {"RUNNING", "CANCELLED", "SKIPPED"},
    "RUNNING": {
        "SUCCEEDED",
        "FAILED",
        "RETRY_WAIT",
        "CANCELLED",
        "TIMED_OUT",
    },
    "RETRY_WAIT": {"READY", "CANCELLED", "TIMED_OUT"},
    "SUCCEEDED": set(),
    "FAILED": set(),
    "CANCELLED": set(),
    "TIMED_OUT": set(),
    "SKIPPED": set(),
}


TERMINAL_STATUSES = {
    "SUCCEEDED",
    "FAILED",
    "CANCELLED",
    "TIMED_OUT",
    "SKIPPED",
}


async def get_node_execution(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
) -> NodeExecution:
    """Retrieve a node execution belonging to a workflow execution."""

    statement = select(NodeExecution).where(
        NodeExecution.id == node_execution_id,
        NodeExecution.execution_id == execution_id,
    )

    result = await db.execute(statement)
    node_execution = result.scalar_one_or_none()

    if node_execution is None:
        raise NodeExecutionNotFoundError("Node execution not found.")

    return node_execution


async def transition_node_execution(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
    new_status: str,
    output_data: dict[str, Any] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    next_retry_at: datetime | None = None,
) -> NodeExecution:
    """
    Change a node execution's status after validating its transition.

    The caller owns the database transaction.
    """

    statement = (
        select(NodeExecution)
        .where(
            NodeExecution.id == node_execution_id,
            NodeExecution.execution_id == execution_id,
        )
        .with_for_update()
    )

    result = await db.execute(statement)
    node_execution = result.scalar_one_or_none()

    if node_execution is None:
        raise NodeExecutionNotFoundError("Node execution not found.")

    current_status = node_execution.status

    allowed_statuses = ALLOWED_TRANSITIONS.get(current_status)

    if allowed_statuses is None or new_status not in allowed_statuses:
        raise InvalidNodeExecutionTransitionError(
            f"Transition from {current_status} to {new_status} is not allowed."
        )

    now = datetime.now(timezone.utc)

    if new_status == "RUNNING":
        node_execution.started_at = node_execution.started_at or now

    if new_status == "RETRY_WAIT":
        if next_retry_at is None:
            raise NodeExecutionValidationError(
                "next_retry_at is required when entering RETRY_WAIT."
            )

        if next_retry_at.tzinfo is None:
            raise NodeExecutionValidationError(
                "next_retry_at must be timezone-aware."
            )

        node_execution.next_retry_at = next_retry_at

    else:
        node_execution.next_retry_at = None

    if new_status == "SUCCEEDED":
        node_execution.output_data = output_data or {}
        node_execution.error_code = None
        node_execution.error_message = None

    elif new_status in {"FAILED", "TIMED_OUT"}:
        node_execution.error_code = error_code
        node_execution.error_message = error_message

    elif new_status == "CANCELLED":
        node_execution.error_code = error_code
        node_execution.error_message = error_message

    node_execution.status = new_status

    if new_status in TERMINAL_STATUSES:
        node_execution.completed_at = now

    else:
        node_execution.completed_at = None

    await db.flush()

    return node_execution


async def get_execution_node_records(
    db: AsyncSession,
    *,
    execution_id: UUID,
) -> list[NodeExecution]:
    """Retrieve all node execution records for one workflow execution."""

    statement = (
        select(NodeExecution)
        .where(NodeExecution.execution_id == execution_id)
        .order_by(NodeExecution.created_at, NodeExecution.id)
    )

    result = await db.execute(statement)

    return list(result.scalars().all())
