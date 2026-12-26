
"""Services for managing task attempts, leases, retries, and fencing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.node_execution import NodeExecution
from orchestrator.db.models.task_attempt import TaskAttempt
from orchestrator.db.models.worker_instance import WorkerInstance


# ---------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------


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


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def _get_node_execution(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
) -> NodeExecution:
    """Retrieve and lock a node execution."""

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


async def _get_task_attempt(
    db: AsyncSession,
    *,
    node_execution_id: UUID,
    attempt_id: UUID,
) -> TaskAttempt:
    """Retrieve and lock a task attempt."""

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


async def _get_worker(
    db: AsyncSession,
    *,
    worker_instance_id: UUID,
) -> WorkerInstance:
    """Retrieve and lock a worker."""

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


def _validate_current_attempt(
    node_execution: NodeExecution,
    attempt: TaskAttempt,
    fencing_token: int,
    *,
    now: datetime,
) -> None:
    """Validate ownership and lease of the current attempt."""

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

    if attempt.lease_expires_at <= now:
        raise StaleTaskAttemptError(
            "Task attempt lease has expired."
        )


async def _release_worker_capacity(
    db: AsyncSession,
    *,
    attempt: TaskAttempt,
) -> None:
    """Release one worker concurrency slot."""

    if attempt.worker_instance_id is None:
        return

    worker = await _get_worker(
        db,
        worker_instance_id=attempt.worker_instance_id,
    )

    if worker.active_tasks <= 0:
        raise TaskAttemptServiceError(
            "Worker active task counter is inconsistent."
        )

    worker.active_tasks -= 1


# ---------------------------------------------------------------------
# Create task attempt
# ---------------------------------------------------------------------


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

    # Lock order: Node -> Worker.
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

    maximum_attempts = node_execution.max_retries + 1

    if node_execution.attempt_count >= maximum_attempts:
        raise InvalidTaskAttemptStateError(
            "Maximum task attempts have been reached."
        )

    now = _utc_now()

    attempt_number = node_execution.attempt_count + 1

    # The node row lock serializes attempt-number generation.
    # Therefore, each new attempt receives a higher token.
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
        input_data=node_execution.input_data or {},
    )

    node_execution.attempt_count = attempt_number

    # Do not mark the node RUNNING until the worker starts it.
    worker.active_tasks += 1

    db.add(attempt)
    await db.flush()

    return attempt


# ---------------------------------------------------------------------
# Start task attempt
# ---------------------------------------------------------------------


async def start_task_attempt(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
    attempt_id: UUID,
    fencing_token: int,
) -> TaskAttempt:
    """Start a claimed task attempt."""

    now = _utc_now()

    # Lock order: Node -> Attempt.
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
        now=now,
    )

    if attempt.status != "CLAIMED":
        raise InvalidTaskAttemptStateError(
            "Only claimed attempts can be started."
        )

    if node_execution.status != "QUEUED":
        raise InvalidTaskAttemptStateError(
            "Node execution is not queued."
        )

    attempt.status = "RUNNING"
    attempt.started_at = now
    attempt.heartbeat_at = now

    node_execution.status = "RUNNING"
    node_execution.started_at = (
        node_execution.started_at or now
    )

    await db.flush()

    return attempt


# ---------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------


async def heartbeat_task_attempt(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
    attempt_id: UUID,
    fencing_token: int,
    lease_duration_seconds: int = 60,
) -> TaskAttempt:
    """Renew the lease of an active task attempt."""

    if lease_duration_seconds <= 0:
        raise TaskAttemptValidationError(
            "Lease duration must be positive."
        )

    now = _utc_now()

    # Lock order: Node -> Attempt.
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
        now=now,
    )

    if attempt.status != "RUNNING":
        raise InvalidTaskAttemptStateError(
            "Only running attempts can send heartbeats."
        )

    attempt.heartbeat_at = now
    attempt.lease_expires_at = now + timedelta(
        seconds=lease_duration_seconds
    )

    await db.flush()

    return attempt


# ---------------------------------------------------------------------
# Complete task attempt
# ---------------------------------------------------------------------


async def complete_task_attempt(
    db: AsyncSession,
    *,
    execution_id: UUID,
    node_execution_id: UUID,
    attempt_id: UUID,
    fencing_token: int,
    success: bool,
    output_data: dict[str, Any] | None = None,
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

    now = _utc_now()

    # Lock order: Node -> Attempt -> Worker.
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
        now=now,
    )

    if attempt.status != "RUNNING":
        raise InvalidTaskAttemptStateError(
            "Only running attempts can be completed."
        )

    if node_execution.status != "RUNNING":
        raise InvalidTaskAttemptStateError(
            "Node execution is not running."
        )

    attempt.completed_at = now
    attempt.lease_expires_at = None
    attempt.output_data = output_data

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
            node_execution.error_code = error_code
            node_execution.error_message = error_message
            node_execution.completed_at = None

        else:
            node_execution.status = "FAILED"
            node_execution.error_code = error_code
            node_execution.error_message = error_message
            node_execution.next_retry_at = None
            node_execution.completed_at = now

    await _release_worker_capacity(
        db,
        attempt=attempt,
    )

    await db.flush()

    return attempt


# ---------------------------------------------------------------------
# Recover expired task attempts
# ---------------------------------------------------------------------


async def recover_expired_task_attempts(
    db: AsyncSession,
    *,
    batch_size: int = 100,
    retry_delay_seconds: int = 30,
) -> list[TaskAttempt]:
    """Abandon expired attempts and safely release worker capacity."""

    if not 1 <= batch_size <= 1000:
        raise TaskAttemptValidationError(
            "Batch size must be between 1 and 1000."
        )

    if retry_delay_seconds < 0:
        raise TaskAttemptValidationError(
            "Retry delay cannot be negative."
        )

    now = _utc_now()

    # First retrieve candidate IDs without locking attempts.
    # Each candidate is then locked in the consistent order:
    # Node -> Attempt -> Worker.
    statement = (
        select(
            TaskAttempt.id,
            TaskAttempt.node_execution_id,
        )
        .where(
            TaskAttempt.status.in_(ACTIVE_ATTEMPT_STATUSES),
            TaskAttempt.lease_expires_at <= now,
        )
        .order_by(
            TaskAttempt.lease_expires_at,
            TaskAttempt.id,
        )
        .limit(batch_size)
    )

    result = await db.execute(statement)
    candidates = result.all()

    recovered_attempts: list[TaskAttempt] = []

    for attempt_id, node_execution_id in candidates:

        # Find the parent execution ID.
        # The node is locked before the attempt.
        node_statement = (
            select(NodeExecution)
            .where(NodeExecution.id == node_execution_id)
        )

        node_result = await db.execute(node_statement)
        node_record = node_result.scalar_one_or_none()

        if node_record is None:
            continue

        node_execution = await _get_node_execution(
            db,
            execution_id=node_record.execution_id,
            node_execution_id=node_execution_id,
        )

        attempt = await _get_task_attempt(
            db,
            node_execution_id=node_execution_id,
            attempt_id=attempt_id,
        )

        # Another recovery process may already have handled it.
        if attempt.status not in ACTIVE_ATTEMPT_STATUSES:
            continue

        if (
            attempt.lease_expires_at is None
            or attempt.lease_expires_at > now
        ):
            continue

        # Mark the expired attempt as abandoned.
        attempt.status = "ABANDONED"
        attempt.completed_at = now
        attempt.lease_expires_at = None
        attempt.error_code = "LEASE_EXPIRED"
        attempt.error_message = (
            "Worker lease expired before task completion."
        )

        await _release_worker_capacity(
            db,
            attempt=attempt,
        )

        # Only the latest attempt may change the node state.
        if (
            node_execution.attempt_count == attempt.fencing_token
            and node_execution.status in {"QUEUED", "RUNNING"}
        ):
            can_retry = (
                attempt.attempt_number
                <= node_execution.max_retries
            )

            if can_retry:
                node_execution.status = "RETRY_WAIT"
                node_execution.next_retry_at = (
                    now + timedelta(seconds=retry_delay_seconds)
                )
                node_execution.completed_at = None
                node_execution.error_code = "LEASE_EXPIRED"
                node_execution.error_message = (
                    "Task will be retried after lease expiration."
                )

            else:
                node_execution.status = "FAILED"
                node_execution.next_retry_at = None
                node_execution.completed_at = now
                node_execution.error_code = "LEASE_EXPIRED"
                node_execution.error_message = (
                    "Task failed because its worker lease expired "
                    "and no retries remain."
                )

        recovered_attempts.append(attempt)

    await db.flush()

    return recovered_attempts
