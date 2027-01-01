
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.worker_instance import WorkerInstance


# ============================================================
# Exceptions
# ============================================================


class WorkerServiceError(Exception):
    """Base exception for worker service errors."""


class WorkerNotFoundError(WorkerServiceError):
    """Raised when a worker instance does not exist."""


class WorkerAlreadyRegisteredError(WorkerServiceError):
    """Raised when a worker instance is already registered."""


class InvalidWorkerStateError(WorkerServiceError):
    """Raised when an operation is invalid for the worker state."""


class WorkerCapacityError(WorkerServiceError):
    """Raised when worker capacity is invalid or unavailable."""


class WorkerValidationError(WorkerServiceError):
    """Raised when worker input is invalid."""


# ============================================================
# Constants
# ============================================================


WORKER_ACTIVE = "ACTIVE"
WORKER_DRAINING = "DRAINING"
WORKER_UNHEALTHY = "UNHEALTHY"
WORKER_STOPPED = "STOPPED"

VALID_WORKER_STATES = {
    WORKER_ACTIVE,
    WORKER_DRAINING,
    WORKER_UNHEALTHY,
    WORKER_STOPPED,
}


# ============================================================
# Internal helpers
# ============================================================


async def _get_worker(
    db: AsyncSession,
    worker_instance_id: UUID,
    *,
    lock: bool = False,
) -> WorkerInstance:
    statement = select(WorkerInstance).where(
        WorkerInstance.id == worker_instance_id
    )

    if lock:
        statement = statement.with_for_update()

    result = await db.execute(statement)
    worker = result.scalar_one_or_none()

    if worker is None:
        raise WorkerNotFoundError(
            f"Worker instance {worker_instance_id} was not found."
        )

    return worker


def _validate_worker_state(worker: WorkerInstance) -> None:
    if worker.status not in VALID_WORKER_STATES:
        raise InvalidWorkerStateError(
            f"Worker has an unknown state: {worker.status}."
        )


def _validate_worker_capacity(worker: WorkerInstance) -> None:
    if worker.max_concurrency <= 0:
        raise WorkerCapacityError(
            "Worker maximum concurrency must be positive."
        )

    if worker.active_tasks < 0:
        raise WorkerCapacityError(
            "Worker active task count cannot be negative."
        )

    if worker.active_tasks > worker.max_concurrency:
        raise WorkerCapacityError(
            "Worker active task count exceeds maximum concurrency."
        )


# ============================================================
# Worker registration
# ============================================================


async def register_worker(
    db: AsyncSession,
    *,
    worker_id: str,
    instance_id: str,
    hostname: str,
    max_concurrency: int,
    capabilities: dict[str, Any] | None = None,
    metadata_json: dict[str, Any] | None = None,
) -> WorkerInstance:
    """
    Register a new worker instance.

    Each worker process must use a unique instance_id.
    """

    worker_id = worker_id.strip()
    instance_id = instance_id.strip()
    hostname = hostname.strip()

    if not worker_id or not instance_id or not hostname:
        raise WorkerValidationError(
            "Worker ID, instance ID and hostname are required."
        )

    if max_concurrency <= 0:
        raise WorkerCapacityError(
            "Maximum concurrency must be greater than zero."
        )

    existing_statement = select(WorkerInstance).where(
        WorkerInstance.instance_id == instance_id
    ).with_for_update()

    existing_result = await db.execute(existing_statement)

    if existing_result.scalar_one_or_none() is not None:
        raise WorkerAlreadyRegisteredError(
            f"Worker instance {instance_id} is already registered."
        )

    now = datetime.now(UTC)

    worker = WorkerInstance(
        id=uuid4(),
        worker_id=worker_id,
        instance_id=instance_id,
        hostname=hostname,
        status=WORKER_ACTIVE,
        max_concurrency=max_concurrency,
        active_tasks=0,
        capabilities=capabilities or {},
        metadata_json=metadata_json or {},
        last_heartbeat_at=now,
        started_at=now,
    )

    db.add(worker)
    await db.flush()

    return worker


# ============================================================
# Worker retrieval
# ============================================================


async def get_worker(
    db: AsyncSession,
    *,
    worker_instance_id: UUID,
) -> WorkerInstance:
    """Retrieve a worker instance by its database ID."""

    return await _get_worker(
        db,
        worker_instance_id,
    )


async def list_workers(
    db: AsyncSession,
    *,
    worker_status: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[WorkerInstance]:
    """Retrieve worker instances with optional status filtering."""

    if offset < 0:
        raise WorkerValidationError(
            "Offset cannot be negative."
        )

    if not 1 <= limit <= 1000:
        raise WorkerValidationError(
            "Limit must be between 1 and 1000."
        )

    if (
        worker_status is not None
        and worker_status not in VALID_WORKER_STATES
    ):
        raise WorkerValidationError(
            f"Invalid worker status: {worker_status}."
        )

    statement = select(WorkerInstance)

    if worker_status is not None:
        statement = statement.where(
            WorkerInstance.status == worker_status
        )

    statement = (
        statement
        .order_by(
            WorkerInstance.created_at.asc(),
            WorkerInstance.id.asc(),
        )
        .offset(offset)
        .limit(limit)
    )

    result = await db.execute(statement)

    return list(result.scalars().all())


# ============================================================
# Worker heartbeat
# ============================================================


async def heartbeat_worker(
    db: AsyncSession,
    *,
    worker_instance_id: UUID,
) -> WorkerInstance:
    """
    Update worker heartbeat.

    Heartbeats are accepted from ACTIVE and DRAINING workers.
    """

    worker = await _get_worker(
        db,
        worker_instance_id,
        lock=True,
    )

    _validate_worker_state(worker)

    if worker.status not in {
        WORKER_ACTIVE,
        WORKER_DRAINING,
    }:
        raise InvalidWorkerStateError(
            "Only active or draining workers can send heartbeats."
        )

    worker.last_heartbeat_at = datetime.now(UTC)

    await db.flush()

    return worker


# ============================================================
# Worker draining
# ============================================================


async def drain_worker(
    db: AsyncSession,
    *,
    worker_instance_id: UUID,
) -> WorkerInstance:
    """
    Stop assigning new tasks to a worker.

    Existing tasks are allowed to finish.
    """

    worker = await _get_worker(
        db,
        worker_instance_id,
        lock=True,
    )

    _validate_worker_state(worker)

    if worker.status != WORKER_ACTIVE:
        raise InvalidWorkerStateError(
            "Only active workers can enter draining state."
        )

    worker.status = WORKER_DRAINING

    await db.flush()

    return worker


# ============================================================
# Worker shutdown
# ============================================================


async def stop_worker(
    db: AsyncSession,
    *,
    worker_instance_id: UUID,
) -> WorkerInstance:
    """
    Stop a worker instance.

    A worker must have no active tasks before it can stop.
    """

    worker = await _get_worker(
        db,
        worker_instance_id,
        lock=True,
    )

    _validate_worker_state(worker)
    _validate_worker_capacity(worker)

    if worker.status not in {
        WORKER_ACTIVE,
        WORKER_DRAINING,
        WORKER_UNHEALTHY,
    }:
        raise InvalidWorkerStateError(
            "Worker is already stopped."
        )

    if worker.active_tasks != 0:
        raise InvalidWorkerStateError(
            "Worker cannot stop while active tasks remain."
        )

    worker.status = WORKER_STOPPED
    worker.stopped_at = datetime.now(UTC)

    await db.flush()

    return worker


# ============================================================
# Worker health management
# ============================================================


async def mark_worker_unhealthy(
    db: AsyncSession,
    *,
    worker_instance_id: UUID,
    reason: str,
) -> WorkerInstance:
    """Mark an active or draining worker as unhealthy."""

    worker = await _get_worker(
        db,
        worker_instance_id,
        lock=True,
    )

    _validate_worker_state(worker)

    reason = reason.strip()

    if not reason:
        raise WorkerValidationError(
            "A reason is required when marking a worker unhealthy."
        )

    if worker.status not in {
        WORKER_ACTIVE,
        WORKER_DRAINING,
    }:
        raise InvalidWorkerStateError(
            "Only active or draining workers can become unhealthy."
        )

    worker.status = WORKER_UNHEALTHY
    worker.error_message = reason

    await db.flush()

    return worker


async def mark_stale_workers_unhealthy(
    db: AsyncSession,
    *,
    heartbeat_timeout_seconds: int = 60,
    batch_size: int = 100,
) -> list[WorkerInstance]:
    """
    Mark workers unhealthy when their heartbeat expires.

    Uses row locking and SKIP LOCKED so multiple health-check
    processes can safely process different workers.
    """

    if heartbeat_timeout_seconds <= 0:
        raise WorkerValidationError(
            "Heartbeat timeout must be positive."
        )

    if not 1 <= batch_size <= 1000:
        raise WorkerValidationError(
            "Batch size must be between 1 and 1000."
        )

    now = datetime.now(UTC)
    cutoff = now - timedelta(
        seconds=heartbeat_timeout_seconds
    )

    statement = (
        select(WorkerInstance)
        .where(
            WorkerInstance.status.in_(
                [WORKER_ACTIVE, WORKER_DRAINING]
            ),
            WorkerInstance.last_heartbeat_at < cutoff,
        )
        .order_by(
            WorkerInstance.last_heartbeat_at.asc(),
            WorkerInstance.id.asc(),
        )
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    result = await db.execute(statement)
    workers = list(result.scalars().all())

    for worker in workers:
        worker.status = WORKER_UNHEALTHY
        worker.error_message = (
            "Worker heartbeat deadline exceeded."
        )

    await db.flush()

    return workers


# ============================================================
# Worker recovery
# ============================================================


async def recover_worker(
    db: AsyncSession,
    *,
    worker_instance_id: UUID,
) -> WorkerInstance:
    """
    Recover an unhealthy worker after explicit health verification.

    Recovery does not reset active task counts.
    """

    worker = await _get_worker(
        db,
        worker_instance_id,
        lock=True,
    )

    _validate_worker_state(worker)
    _validate_worker_capacity(worker)

    if worker.status != WORKER_UNHEALTHY:
        raise InvalidWorkerStateError(
            "Only unhealthy workers can be recovered."
        )

    worker.status = WORKER_ACTIVE
    worker.last_heartbeat_at = datetime.now(UTC)
    worker.error_message = None

    await db.flush()

    return worker
