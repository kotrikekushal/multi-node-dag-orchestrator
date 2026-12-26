
"""Services for managing task attempts, leases, retries, and fencing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.node_execution import NodeExecution
from orchestrator.db.models.task_attempt import TaskAttempt
from orchestrator.db.models.worker_instance import WorkerInstance


class TaskAttemptServiceError(Exception):
    """Base exception for task attempt service errors."""


class NodeExecutionNotFoundError(TaskAttemptServiceError):
    """Raised when a node execution cannot be found."""


class TaskAttemptNotFoundError(TaskAttemptServiceError):
    """Raised when a task attempt cannot be found."""


class WorkerNotFoundError(TaskAttemptServiceError):
    """Raised when a worker cannot be found."""


class WorkerUnavailableError(TaskAttemptServiceError):
    """Raised when a worker cannot accept tasks."""


class InvalidTaskAttemptStateError(TaskAttemptServiceError):
    """Raised when an attempt is in an invalid state."""


class StaleTaskAttemptError(TaskAttemptServiceError):
    """Raised when an outdated attempt tries to update execution state."""


class TaskAttemptValidationError(TaskAttemptServiceError):
    """Raised when task attempt input is invalid."""


ACTIVE_ATTEMPT_STATUSES = {"CLAIMED", "RUNNING"}

TERMINAL_ATTEMPT_STATUSES = {
    "SUCCEEDED",
    "FAILED",
    "TIMED_OUT",
    "CANCELLED",
    "ABANDONED",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def _get_node_execution(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
) -> NodeExecution:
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
        raise NodeExecutionNotFoundError(
            "Node execution not found."
        )

    return node_execution


async def _get_worker(
    db: AsyncSession,
    *,
    worker_instance_id: UUID,
) -> WorkerInstance:
    statement = (
        select(WorkerInstance)
        .where(WorkerInstance.id == worker_instance_id)
        .with_for_update()
    )

    result = await db.execute(statement)
    worker = result.scalar_one_or_none()

    if worker is None:
        raise WorkerNotFoundError("Worker not found.")

    return worker


async def _get_task_attempt(
    db: AsyncSession,
    *,
    node_execution_id: UUID,
    attempt_id: UUID,
) -> TaskAttempt:
    statement = (
        select(TaskAttempt)
        .where(
            TaskAttempt.id == attempt_id,
            TaskAttempt.node_execution_id == node_execution_id,
        )
        .with_for_update()
    )

    result = await db.execute(statement)
    attempt = result.scalar_one_or_none()

    if attempt is None:
        raise TaskAttemptNotFoundError(
            "Task attempt not found."
        )

    return attempt


def _validate_current_attempt(
    node_execution: NodeExecution,
    attempt: TaskAttempt,
    fencing_token: int,
) -> None:
    if attempt.fencing_token != fencing_token:
        raise StaleTaskAttemptError(
            "Invalid fencing token."
        )

    if node_execution.attempt_count != fencing_token:
        raise StaleTaskAttemptError(
            "A newer task attempt already exists."
        )

    if attempt.status not in ACTIVE_ATTEMPT_STATUSES:
        raise InvalidTaskAttemptStateError(
            "Task attempt is not active."
        )

    if attempt.lease_expires_at is None:
        raise InvalidTaskAttemptStateError(
            "Task attempt has no active lease."
        )

    if attempt.lease_expires_at <= _utc_now():
        raise StaleTaskAttemptError(
            "Task attempt lease has expired."
        )


async def create_task_attempt(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
    worker_instance_id: UUID,
    lease_duration_seconds: int = 60,
) -> TaskAttempt:
    """Claim a queued node and create its next task attempt."""

    if lease_duration_seconds <= 0:
        raise TaskAttemptValidationError(
            "Lease duration must be positive."
        )

    node_execution = await _get_node_execution(
        db,
        execution_id=execution_id,
        node_execution_id=node_execution_id,
    )

    worker = await _get_worker(
        db,
        worker_instance_id=worker_instance_id,
    )

    if node_execution.status != "QUEUED":
        raise InvalidTaskAttemptStateError(
            "Only queued nodes can be claimed."
        )

    if worker.status != "ACTIVE":
        raise WorkerUnavailableError(
            "Worker is not active."
        )

    if worker.active_tasks >= worker.max_concurrency:
        raise WorkerUnavailableError(
            "Worker has reached its maximum concurrency."
        )

    if node_execution.attempt_count >= node_execution.max_retries + 1:
        raise InvalidTaskAttemptStateError(
            "Maximum task attempts have been reached."
        )

    now = _utc_now()

    attempt_number = node_execution.attempt_count + 1

    # The attempt number acts as a monotonically increasing
    # fencing token for this node execution.
    fencing_token = attempt_number

    attempt = TaskAttempt(
        id=uuid4(),
        node_execution_id=node_execution.id,
        worker_instance_id=worker.id,
        attempt_number=attempt_number,
        fencing_token=fencing_token,
        status="CLAIMED",
        lease_expires_at=now + timedelta(
            seconds=lease_duration_seconds
        ),
        heartbeat_at=now,
        input_data=node_execution.input_data,
    )

    node_execution.attempt_count = attempt_number
    node_execution.status = "RUNNING"
    node_execution.started_at = node_execution.started_at or now

    worker.active_tasks += 1

    db.add(attempt)
    await db.flush()

    return attempt


async def start_task_attempt(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
    attempt_id: UUID,
    fencing_token: int,
) -> TaskAttempt:
    """Mark a claimed task attempt as running."""

    node_execution = await _get_node_execution(
        db,
        execution_id=execution_id,
        node_execution_id=node_execution_id,
    )

    attempt = await _get_task_attempt(
        db,
        node_execution_id=node_execution_id,
        attempt_id=attempt_id,
    )

    _validate_current_attempt(
        node_execution,
        attempt,
        fencing_token,
    )

    if attempt.status != "CLAIMED":
        raise InvalidTaskAttemptStateError(
            "Only claimed attempts can be started."
        )

    now = _utc_now()

    attempt.status = "RUNNING"
    attempt.started_at = now
    attempt.heartbeat_at = now

    await db.flush()

    return attempt


async def heartbeat_task_attempt(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
    attempt_id: UUID,
    fencing_token: int,
    lease_duration_seconds: int = 60,
) -> TaskAttempt:
    """Extend the lease of an active task attempt."""

    if lease_duration_seconds <= 0:
        raise TaskAttemptValidationError(
            "Lease duration must be positive."
        )

    node_execution = await _get_node_execution(
        db,
        execution_id=execution_id,
        node_execution_id=node_execution_id,
    )

    attempt = await _get_task_attempt(
        db,
        node_execution_id=node_execution_id,
        attempt_id=attempt_id,
    )

    _validate_current_attempt(
        node_execution,
        attempt,
        fencing_token,
    )

    now = _utc_now()

    attempt.heartbeat_at = now
    attempt.lease_expires_at = now + timedelta(
        seconds=lease_duration_seconds
    )

    await db.flush()

    return attempt


async def complete_task_attempt(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
    attempt_id: UUID,
    fencing_token: int,
    success: bool,
    output_data: dict | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    retry_delay_seconds: int = 30,
) -> TaskAttempt:
    """Complete an attempt and update its node execution."""

    if retry_delay_seconds < 0:
        raise TaskAttemptValidationError(
            "Retry delay cannot be negative."
        )

    if not success and not error_code and not error_message:
        raise TaskAttemptValidationError(
            "A failed attempt must include an error code or message."
        )

    node_execution = await _get_node_execution(
        db,
        execution_id=execution_id,
        node_execution_id=node_execution_id,
    )

    attempt = await _get_task_attempt(
        db,
        node_execution_id=node_execution_id,
        attempt_id=attempt_id,
    )

    _validate_current_attempt(
        node_execution,
        attempt,
        fencing_token,
    )

    if attempt.status != "RUNNING":
        raise InvalidTaskAttemptStateError(
            "Only running attempts can be completed."
        )

    now = _utc_now()

    attempt.completed_at = now
    attempt.lease_expires_at = None
    attempt.output_data = output_data

    worker = None

    if attempt.worker_instance_id is not None:
        worker = await _get_worker(
            db,
            worker_instance_id=attempt.worker_instance_id,
        )

    if worker is not None:
        worker.active_tasks = max(0, worker.active_tasks - 1)

    if success:
        attempt.status = "SUCCEEDED"

        node_execution.status = "SUCCEEDED"
        node_execution.output_data = output_data or {}
        node_execution.error_code = None
        node_execution.error_message = None
        node_execution.next_retry_at = None
        node_execution.completed_at = now

    else:
        attempt.status = "FAILED"
        attempt.error_code = error_code
        attempt.error_message = error_message

        can_retry = (
            attempt.attempt_number <= node_execution.max_retries
        )

        if can_retry:
            node_execution.status = "RETRY_WAIT"
            node_execution.next_retry_at = (
                now + timedelta(seconds=retry_delay_seconds)
            )
            node_execution.completed_at = None
        else:
            node_execution.status = "FAILED"
            node_execution.error_code = error_code
            node_execution.error_message = error_message
            node_execution.next_retry_at = None
            node_execution.completed_at = now

    await db.flush()

    return attempt
