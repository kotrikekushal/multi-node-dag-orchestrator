import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from conftest import TestSessionFactory
from orchestrator.db.models.node_execution import NodeExecution
from orchestrator.db.models.outbox_event import OutboxEvent
from orchestrator.db.models.workflow_execution import WorkflowExecution
from orchestrator.services.scheduler_service import (
    InvalidNodeDependenciesError,
    InvalidWorkflowExecutionStateError,
    WorkflowExecutionNotFoundError,
    schedule_ready_nodes,
)


async def get_node(db, execution_id, node_id):
    result = await db.execute(
        select(NodeExecution).where(
            NodeExecution.execution_id == execution_id,
            NodeExecution.node_id == node_id,
        )
    )
    return result.scalar_one()


def test_schedule_initial_ready_node(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def schedule():
        async with TestSessionFactory() as db:
            scheduled = await schedule_ready_nodes(
                db,
                execution_id=execution_id,
            )
            await db.commit()
            return [node.node_id for node in scheduled]

    scheduled_ids = asyncio.run(schedule())

    assert scheduled_ids == ["node_a"]

    async def verify():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id, "node_a")
            result = await db.execute(
                select(OutboxEvent).where(
                    OutboxEvent.aggregate_id == node.id
                )
            )
            return node.status, list(result.scalars().all())

    status, events = asyncio.run(verify())

    assert status == "READY"
    assert len(events) == 1
    assert events[0].event_type == "NODE_READY"


def test_schedule_dependent_node_after_parent_succeeds(
    client,
    execution_context,
):
    execution_id = execution_context["execution_id"]

    async def mark_parent_succeeded():
        async with TestSessionFactory() as db:
            parent = await get_node(db, execution_id, "node_a")
            parent.status = "SUCCEEDED"
            parent.completed_at = datetime.now(timezone.utc)
            await db.commit()

    asyncio.run(mark_parent_succeeded())

    async def schedule():
        async with TestSessionFactory() as db:
            scheduled = await schedule_ready_nodes(
                db,
                execution_id=execution_id,
            )
            await db.commit()
            return [node.node_id for node in scheduled]

    assert asyncio.run(schedule()) == ["node_b"]


def test_do_not_schedule_node_with_pending_dependency(
    client,
    execution_context,
):
    execution_id = execution_context["execution_id"]

    async def schedule():
        async with TestSessionFactory() as db:
            scheduled = await schedule_ready_nodes(
                db,
                execution_id=execution_id,
            )
            await db.commit()
            return [node.node_id for node in scheduled]

    scheduled_ids = asyncio.run(schedule())

    assert "node_b" not in scheduled_ids


def test_schedule_retry_when_retry_time_has_arrived(
    client,
    execution_context,
):
    execution_id = execution_context["execution_id"]

    async def prepare_and_schedule():
        async with TestSessionFactory() as db:
            node = await get_node(db, execution_id, "node_a")
            node.status = "RETRY_WAIT"
            node.next_retry_at = (
                datetime.now(timezone.utc) - timedelta(seconds=5)
            )
            await db.flush()

            scheduled = await schedule_ready_nodes(
                db,
                execution_id=execution_id,
            )
            await db.commit()
            return [item.node_id for item in scheduled]

    assert "node_a" in asyncio.run(prepare_and_schedule())


def test_reject_invalid_batch_size(client, execution_context):
    async def schedule():
        async with TestSessionFactory() as db:
            return await schedule_ready_nodes(
                db,
                execution_id=execution_context["execution_id"],
                batch_size=0,
            )

    with pytest.raises(ValueError, match="batch_size"):
        asyncio.run(schedule())


def test_reject_missing_execution(client):
    async def schedule():
        async with TestSessionFactory() as db:
            return await schedule_ready_nodes(
                db,
                execution_id=uuid4(),
            )

    with pytest.raises(WorkflowExecutionNotFoundError):
        asyncio.run(schedule())


def test_reject_terminal_execution(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def mark_terminal():
        async with TestSessionFactory() as db:
            execution = await db.get(WorkflowExecution, execution_id)
            execution.status = "SUCCEEDED"
            execution.completed_at = datetime.now(timezone.utc)
            await db.commit()

    asyncio.run(mark_terminal())

    async def schedule():
        async with TestSessionFactory() as db:
            return await schedule_ready_nodes(
                db,
                execution_id=execution_id,
            )

    with pytest.raises(InvalidWorkflowExecutionStateError):
        asyncio.run(schedule())


def test_reject_unknown_dependency(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def add_invalid_node():
        async with TestSessionFactory() as db:
            node = NodeExecution(
                id=uuid4(),
                execution_id=execution_id,
                node_id=f"invalid-{uuid4().hex[:8]}",
                node_name="Invalid Node",
                task_type="test",
                status="PENDING",
                config={},
                dependencies=["missing-node"],
                timeout_seconds=300,
                max_retries=3,
            )
            db.add(node)
            await db.flush()

            return await schedule_ready_nodes(
                db,
                execution_id=execution_id,
            )

    with pytest.raises(InvalidNodeDependenciesError):
        asyncio.run(add_invalid_node())