import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from conftest import TestSessionFactory
from orchestrator.db.models.node_execution import NodeExecution
from orchestrator.db.models.task_attempt import TaskAttempt
from orchestrator.db.models.worker_instance import WorkerInstance
from orchestrator.services.task_attempt_service import (
    InvalidTaskAttemptStateError,
    StaleTaskAttemptError,
    TaskAttemptValidationError,
    WorkerUnavailableError,
    complete_task_attempt,
    create_task_attempt,
    heartbeat_task_attempt,
    recover_expired_task_attempts,
    start_task_attempt,
)


async def get_node(db, execution_id):
    result = await db.execute(
        select(NodeExecution).where(
            NodeExecution.execution_id == execution_id,
            NodeExecution.node_id == "node_a",
        )
    )
    return result.scalar_one()


async def create_worker(db, max_concurrency=2):
    worker = WorkerInstance(
        id=uuid4(),
        worker_id=f"worker-{uuid4().hex[:8]}",
        instance_id=f"instance-{uuid4().hex[:8]}",
        hostname="test-worker",
        status="ACTIVE",
        max_concurrency=max_concurrency,
        active_tasks=0,
        capabilities={},
        metadata_json={},
        last_heartbeat_at=datetime.now(timezone.utc),
    )
    db.add(worker)
    await db.flush()
    return worker


def test_create_task_attempt(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def create_attempt():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id)
            node.status = "QUEUED"

            worker = await create_worker(db)

            attempt = await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                worker_instance_id=worker.id,
            )

            await db.commit()
            return attempt.id, node.id, worker.id

    attempt_id, node_id, worker_id = asyncio.run(create_attempt())

    async def verify():
        async with TestSessionFactory() as db:
            attempt = await db.get(TaskAttempt, attempt_id)
            node = await db.get(NodeExecution, node_id)
            worker = await db.get(WorkerInstance, worker_id)
            return attempt, node, worker

    attempt, node, worker = asyncio.run(verify())

    assert attempt.status == "CLAIMED"
    assert attempt.attempt_number == 1
    assert attempt.fencing_token == 1
    assert node.attempt_count == 1
    assert node.status == "QUEUED"
    assert worker.active_tasks == 1


def test_start_task_attempt(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def start():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id)
            node.status = "QUEUED"
            worker = await create_worker(db)

            attempt = await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                worker_instance_id=worker.id,
            )

            started = await start_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
            )

            await db.commit()
            return started.id, node.id

    attempt_id, node_id = asyncio.run(start())

    async def verify():
        async with TestSessionFactory() as db:
            attempt = await db.get(TaskAttempt, attempt_id)
            node = await db.get(NodeExecution, node_id)
            return attempt.status, node.status

    assert asyncio.run(verify()) == ("RUNNING", "RUNNING")


def test_heartbeat_task_attempt(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def heartbeat():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id)
            node.status = "QUEUED"
            worker = await create_worker(db)

            attempt = await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                worker_instance_id=worker.id,
            )

            await start_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
            )

            old_expiry = attempt.lease_expires_at

            updated = await heartbeat_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
                lease_duration_seconds=120,
            )

            await db.commit()
            return old_expiry, updated.lease_expires_at

    old_expiry, new_expiry = asyncio.run(heartbeat())

    assert new_expiry > old_expiry


def test_complete_task_attempt_successfully(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def complete():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id)
            node.status = "QUEUED"
            worker = await create_worker(db)

            attempt = await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                worker_instance_id=worker.id,
            )

            await start_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
            )

            completed = await complete_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
                success=True,
                output_data={"result": 20},
            )

            await db.commit()
            return completed.id, node.id, worker.id

    attempt_id, node_id, worker_id = asyncio.run(complete())

    async def verify():
        async with TestSessionFactory() as db:
            attempt = await db.get(TaskAttempt, attempt_id)
            node = await db.get(NodeExecution, node_id)
            worker = await db.get(WorkerInstance, worker_id)
            return attempt, node, worker

    attempt, node, worker = asyncio.run(verify())

    assert attempt.status == "SUCCEEDED"
    assert attempt.lease_expires_at is None
    assert node.status == "SUCCEEDED"
    assert node.output_data == {"result": 20}
    assert worker.active_tasks == 0


def test_failed_attempt_enters_retry_wait(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def complete_failure():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id)
            node.status = "QUEUED"
            worker = await create_worker(db)

            attempt = await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                worker_instance_id=worker.id,
            )

            await start_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
            )

            await complete_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
                success=False,
                error_code="TASK_FAILED",
                error_message="Temporary failure",
            )

            await db.commit()
            return node.id

    node_id = asyncio.run(complete_failure())

    async def verify():
        async with TestSessionFactory() as db:
            return await db.get(NodeExecution, node_id)

    node = asyncio.run(verify())

    assert node.status == "RETRY_WAIT"
    assert node.next_retry_at is not None
    assert node.completed_at is None


def test_reject_stale_fencing_token(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def setup():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id)
            node.status = "QUEUED"
            worker = await create_worker(db)

            attempt = await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                worker_instance_id=worker.id,
            )

            await start_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
            )

            await db.commit()
            return node.id, attempt.id

    node_id, attempt_id = asyncio.run(setup())

    async def heartbeat():
        async with TestSessionFactory() as db:
            return await heartbeat_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
                attempt_id=attempt_id,
                fencing_token=999,
            )

    with pytest.raises(StaleTaskAttemptError):
        asyncio.run(heartbeat())


def test_reject_worker_at_capacity(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def setup():
        async with TestSessionFactory() as db:
            worker = await create_worker(db, max_concurrency=1)

            node_a = await get_node(db, execution_id)
            node_a.status = "QUEUED"

            node_b = NodeExecution(
                id=uuid4(),
                execution_id=execution_id,
                node_id=f"node-extra-{uuid4().hex[:8]}",
                node_name="Extra Node",
                task_type="test",
                status="QUEUED",
                config={},
                dependencies=[],
                timeout_seconds=300,
                max_retries=2,
            )
            db.add(node_b)
            await db.flush()

            await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node_a.id,
                worker_instance_id=worker.id,
            )

            await db.commit()
            return worker.id, node_b.id

    worker_id, node_id = asyncio.run(setup())

    async def claim():
        async with TestSessionFactory() as db:
            return await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
                worker_instance_id=worker_id,
            )

    with pytest.raises(WorkerUnavailableError):
        asyncio.run(claim())


def test_reject_non_positive_lease_duration(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def claim():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id)
            node.status = "QUEUED"
            worker = await create_worker(db)

            return await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                worker_instance_id=worker.id,
                lease_duration_seconds=0,
            )

    with pytest.raises(TaskAttemptValidationError):
        asyncio.run(claim())


def test_recover_expired_task_attempt(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def prepare():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id)
            node.status = "QUEUED"
            worker = await create_worker(db)

            attempt = await create_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                worker_instance_id=worker.id,
            )

            await start_task_attempt(
                db,
                execution_id=execution_id,
                node_execution_id=node.id,
                attempt_id=attempt.id,
                fencing_token=attempt.fencing_token,
            )

            attempt.lease_expires_at = (
                datetime.now(timezone.utc) - timedelta(seconds=10)
            )

            await db.commit()
            return node.id, attempt.id, worker.id

    node_id, attempt_id, worker_id = asyncio.run(prepare())

    async def recover():
        async with TestSessionFactory() as db:
            recovered = await recover_expired_task_attempts(
                db,
                batch_size=10,
            )
            await db.commit()
            return [attempt.id for attempt in recovered]

    recovered_ids = asyncio.run(recover())

    assert attempt_id in recovered_ids

    async def verify():
        async with TestSessionFactory() as db:
            attempt = await db.get(TaskAttempt, attempt_id)
            node = await db.get(NodeExecution, node_id)
            worker = await db.get(WorkerInstance, worker_id)
            return attempt, node, worker

    attempt, node, worker = asyncio.run(verify())

    assert attempt.status == "ABANDONED"
    assert node.status == "RETRY_WAIT"
    assert worker.active_tasks == 0