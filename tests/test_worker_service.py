
import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from conftest import TestSessionFactory
from orchestrator.db.models.worker_instance import WorkerInstance
from orchestrator.services.worker_service import (
    InvalidWorkerStateError,
    WorkerAlreadyRegisteredError,
    WorkerCapacityError,
    WorkerValidationError,
    drain_worker,
    get_worker,
    heartbeat_worker,
    list_workers,
    mark_stale_workers_unhealthy,
    mark_worker_unhealthy,
    recover_worker,
    register_worker,
    stop_worker,
)


def create_worker(
    *,
    worker_id: str = "worker-1",
    instance_id: str = "instance-1",
    hostname: str = "worker-host",
    max_concurrency: int = 5,
):
    return register_worker(
        db=None,  # Replaced by the test's database session.
        worker_id=worker_id,
        instance_id=instance_id,
        hostname=hostname,
        max_concurrency=max_concurrency,
    )


@pytest.fixture
def worker_context(client):
    async def setup():
        async with TestSessionFactory() as db:
            worker = await register_worker(
                db,
                worker_id="worker-1",
                instance_id="instance-1",
                hostname="worker-host",
                max_concurrency=5,
            )
            await db.commit()
            return worker.id

    return asyncio.run(setup())


def test_register_worker(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            worker = await get_worker(
                db,
                worker_instance_id=worker_context,
            )

            assert worker.worker_id == "worker-1"
            assert worker.instance_id == "instance-1"
            assert worker.hostname == "worker-host"
            assert worker.status == "ACTIVE"
            assert worker.max_concurrency == 5
            assert worker.active_tasks == 0
            assert worker.last_heartbeat_at is not None

    asyncio.run(run_test())


def test_register_duplicate_worker_instance(client):
    async def run_test():
        async with TestSessionFactory() as db:
            await register_worker(
                db,
                worker_id="worker-1",
                instance_id="duplicate-instance",
                hostname="worker-host",
                max_concurrency=5,
            )
            await db.commit()

        async with TestSessionFactory() as db:
            with pytest.raises(WorkerAlreadyRegisteredError):
                await register_worker(
                    db,
                    worker_id="worker-2",
                    instance_id="duplicate-instance",
                    hostname="another-host",
                    max_concurrency=3,
                )

    asyncio.run(run_test())


@pytest.mark.parametrize(
    "worker_id,instance_id,hostname",
    [
        ("", "instance-1", "host"),
        ("worker-1", "", "host"),
        ("worker-1", "instance-1", ""),
    ],
)
def test_register_worker_rejects_blank_identifiers(
    client,
    worker_id,
    instance_id,
    hostname,
):
    async def run_test():
        async with TestSessionFactory() as db:
            with pytest.raises(WorkerValidationError):
                await register_worker(
                    db,
                    worker_id=worker_id,
                    instance_id=instance_id,
                    hostname=hostname,
                    max_concurrency=5,
                )

    asyncio.run(run_test())


def test_register_worker_rejects_invalid_capacity(client):
    async def run_test():
        async with TestSessionFactory() as db:
            with pytest.raises(WorkerCapacityError):
                await register_worker(
                    db,
                    worker_id="worker-1",
                    instance_id="instance-1",
                    hostname="worker-host",
                    max_concurrency=0,
                )

    asyncio.run(run_test())


def test_worker_heartbeat(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            worker = await heartbeat_worker(
                db,
                worker_instance_id=worker_context,
            )

            assert worker.status == "ACTIVE"
            assert worker.last_heartbeat_at is not None

    asyncio.run(run_test())


def test_drain_worker(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            worker = await drain_worker(
                db,
                worker_instance_id=worker_context,
            )

            assert worker.status == "DRAINING"

    asyncio.run(run_test())


def test_drain_worker_rejects_non_active_worker(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            await drain_worker(
                db,
                worker_instance_id=worker_context,
            )
            await db.commit()

        async with TestSessionFactory() as db:
            with pytest.raises(InvalidWorkerStateError):
                await drain_worker(
                    db,
                    worker_instance_id=worker_context,
                )

    asyncio.run(run_test())


def test_stop_worker(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            await drain_worker(
                db,
                worker_instance_id=worker_context,
            )
            await db.commit()

        async with TestSessionFactory() as db:
            worker = await stop_worker(
                db,
                worker_instance_id=worker_context,
            )

            assert worker.status == "STOPPED"
            assert worker.stopped_at is not None

    asyncio.run(run_test())


def test_stop_worker_rejects_active_tasks(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            worker = await db.get(
                WorkerInstance,
                worker_context,
            )
            assert worker is not None

            worker.active_tasks = 1
            await db.commit()

        async with TestSessionFactory() as db:
            with pytest.raises(InvalidWorkerStateError):
                await stop_worker(
                    db,
                    worker_instance_id=worker_context,
                )

    asyncio.run(run_test())


def test_mark_worker_unhealthy(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            worker = await mark_worker_unhealthy(
                db,
                worker_instance_id=worker_context,
                reason="Health check failed.",
            )

            assert worker.status == "UNHEALTHY"
            assert worker.error_message == "Health check failed."

    asyncio.run(run_test())


def test_mark_worker_unhealthy_requires_reason(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            with pytest.raises(WorkerValidationError):
                await mark_worker_unhealthy(
                    db,
                    worker_instance_id=worker_context,
                    reason="   ",
                )

    asyncio.run(run_test())


def test_recover_worker(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            await mark_worker_unhealthy(
                db,
                worker_instance_id=worker_context,
                reason="Temporary failure.",
            )
            await db.commit()

        async with TestSessionFactory() as db:
            worker = await recover_worker(
                db,
                worker_instance_id=worker_context,
            )

            assert worker.status == "ACTIVE"
            assert worker.error_message is None

    asyncio.run(run_test())


def test_recover_worker_rejects_active_worker(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            with pytest.raises(InvalidWorkerStateError):
                await recover_worker(
                    db,
                    worker_instance_id=worker_context,
                )

    asyncio.run(run_test())


def test_mark_stale_workers_unhealthy(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            worker = await db.get(
                WorkerInstance,
                worker_context,
            )
            assert worker is not None

            worker.last_heartbeat_at = (
                datetime.now(UTC) - timedelta(minutes=5)
            )
            await db.flush()

            stale_workers = await mark_stale_workers_unhealthy(
                db,
                heartbeat_timeout_seconds=60,
            )

            assert len(stale_workers) == 1
            assert stale_workers[0].id == worker_context
            assert stale_workers[0].status == "UNHEALTHY"

    asyncio.run(run_test())


def test_list_workers(worker_context):
    async def run_test():
        async with TestSessionFactory() as db:
            workers = await list_workers(
                db,
                worker_status="ACTIVE",
            )

            assert len(workers) == 1
            assert workers[0].id == worker_context

    asyncio.run(run_test())


def test_list_workers_rejects_invalid_status(client):
    async def run_test():
        async with TestSessionFactory() as db:
            with pytest.raises(WorkerValidationError):
                await list_workers(
                    db,
                    worker_status="INVALID",
                )

    asyncio.run(run_test())


def test_list_workers_rejects_invalid_limit(client):
    async def run_test():
        async with TestSessionFactory() as db:
            with pytest.raises(WorkerValidationError):
                await list_workers(
                    db,
                    limit=0,
                )

    asyncio.run(run_test())
