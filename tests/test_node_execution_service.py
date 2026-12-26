import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from conftest import TestSessionFactory
from orchestrator.db.models.node_execution import NodeExecution
from orchestrator.services.node_execution_service import (
    InvalidNodeExecutionTransitionError,
    NodeExecutionNotFoundError,
    NodeExecutionValidationError,
    get_execution_node_records,
    get_node_execution,
    transition_node_execution,
)


async def get_node_id(execution_id, node_id="node_a"):
    async with TestSessionFactory() as db:
        result = await db.execute(
            select(NodeExecution).where(
                NodeExecution.execution_id == execution_id,
                NodeExecution.node_id == node_id,
            )
        )
        return result.scalar_one().id


def test_get_node_execution(client, execution_context):
    execution_id = execution_context["execution_id"]
    node_id = asyncio.run(get_node_id(execution_id))

    async def retrieve():
        async with TestSessionFactory() as db:
            return await get_node_execution(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
            )

    node = asyncio.run(retrieve())

    assert node.id == node_id
    assert node.execution_id == execution_id


def test_get_execution_node_records(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def retrieve():
        async with TestSessionFactory() as db:
            return await get_execution_node_records(
                db,
                execution_id=execution_id,
            )

    nodes = asyncio.run(retrieve())

    assert len(nodes) == 2
    assert {node.node_id for node in nodes} == {"node_a", "node_b"}


def test_transition_pending_to_ready(client, execution_context):
    execution_id = execution_context["execution_id"]
    node_id = asyncio.run(get_node_id(execution_id))

    async def transition():
        async with TestSessionFactory() as db:
            node = await transition_node_execution(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
                new_status="READY",
            )
            await db.commit()
            return node.status

    assert asyncio.run(transition()) == "READY"


def test_transition_running_to_succeeded(client, execution_context):
    execution_id = execution_context["execution_id"]
    node_id = asyncio.run(get_node_id(execution_id))

    async def transition():
        async with TestSessionFactory() as db:
            node = await db.get(NodeExecution, node_id)
            node.status = "RUNNING"
            await db.commit()

        async with TestSessionFactory() as db:
            node = await transition_node_execution(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
                new_status="SUCCEEDED",
                output_data={"result": "success"},
            )
            await db.commit()
            return node

    node = asyncio.run(transition())

    assert node.status == "SUCCEEDED"
    assert node.output_data == {"result": "success"}
    assert node.completed_at is not None


def test_transition_running_to_retry_wait(client, execution_context):
    execution_id = execution_context["execution_id"]
    node_id = asyncio.run(get_node_id(execution_id))
    retry_at = datetime.now(timezone.utc) + timedelta(seconds=30)

    async def transition():
        async with TestSessionFactory() as db:
            node = await db.get(NodeExecution, node_id)
            node.status = "RUNNING"
            await db.commit()

        async with TestSessionFactory() as db:
            node = await transition_node_execution(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
                new_status="RETRY_WAIT",
                next_retry_at=retry_at,
            )
            await db.commit()
            return node

    node = asyncio.run(transition())

    assert node.status == "RETRY_WAIT"
    assert node.next_retry_at == retry_at
    assert node.completed_at is None


def test_reject_retry_without_retry_time(client, execution_context):
    execution_id = execution_context["execution_id"]
    node_id = asyncio.run(get_node_id(execution_id))

    async def transition():
        async with TestSessionFactory() as db:
            node = await db.get(NodeExecution, node_id)
            node.status = "RUNNING"
            await db.commit()

        async with TestSessionFactory() as db:
            return await transition_node_execution(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
                new_status="RETRY_WAIT",
            )

    with pytest.raises(
        NodeExecutionValidationError,
        match="next_retry_at is required",
    ):
        asyncio.run(transition())


def test_reject_naive_retry_datetime(client, execution_context):
    execution_id = execution_context["execution_id"]
    node_id = asyncio.run(get_node_id(execution_id))

    async def transition():
        async with TestSessionFactory() as db:
            node = await db.get(NodeExecution, node_id)
            node.status = "RUNNING"
            await db.commit()

        async with TestSessionFactory() as db:
            return await transition_node_execution(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
                new_status="RETRY_WAIT",
                next_retry_at=datetime.now(),
            )

    with pytest.raises(
        NodeExecutionValidationError,
        match="timezone-aware",
    ):
        asyncio.run(transition())


def test_reject_invalid_transition(client, execution_context):
    execution_id = execution_context["execution_id"]
    node_id = asyncio.run(get_node_id(execution_id))

    async def transition():
        async with TestSessionFactory() as db:
            return await transition_node_execution(
                db,
                execution_id=execution_id,
                node_execution_id=node_id,
                new_status="SUCCEEDED",
            )

    with pytest.raises(InvalidNodeExecutionTransitionError):
        asyncio.run(transition())


def test_reject_missing_node(client, execution_context):
    execution_id = execution_context["execution_id"]

    async def retrieve():
        async with TestSessionFactory() as db:
            return await get_node_execution(
                db,
                execution_id=execution_id,
                node_execution_id=__import__("uuid").uuid4(),
            )

    with pytest.raises(NodeExecutionNotFoundError):
        asyncio.run(retrieve())