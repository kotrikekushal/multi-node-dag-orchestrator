import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from conftest import TestSessionFactory
from orchestrator.db.models.execution_event import ExecutionEvent
from orchestrator.db.models.node_execution import NodeExecution
from orchestrator.db.models.outbox_event import OutboxEvent
from orchestrator.db.models.workflow_execution import WorkflowExecution
from orchestrator.db.models.workflow_version import WorkflowVersion
from orchestrator.services.execution_service import (
    IdempotencyConflictError,
    WorkflowVersionNotPublishedError,
    create_workflow_execution,
)


def test_create_workflow_execution_successfully(
    client,
    execution_context,
):
    execution_id = execution_context["execution_id"]

    async def verify():
        async with TestSessionFactory() as db:
            execution = await db.get(WorkflowExecution, execution_id)

            nodes_result = await db.execute(
                select(NodeExecution).where(
                    NodeExecution.execution_id == execution_id
                )
            )

            events_result = await db.execute(
                select(ExecutionEvent).where(
                    ExecutionEvent.execution_id == execution_id
                )
            )

            outbox_result = await db.execute(
                select(OutboxEvent).where(
                    OutboxEvent.aggregate_id == execution_id
                )
            )

            return (
                execution,
                list(nodes_result.scalars().all()),
                list(events_result.scalars().all()),
                list(outbox_result.scalars().all()),
            )

    execution, nodes, events, outbox = asyncio.run(verify())

    assert execution.status == "PENDING"
    assert len(nodes) == 2
    assert {node.node_id for node in nodes} == {"node_a", "node_b"}

    assert len(events) == 1
    assert events[0].event_type == "EXECUTION_CREATED"

    assert len(outbox) == 1
    assert outbox[0].event_type == "EXECUTION_CREATED"


def test_idempotent_request_returns_existing_execution(
    client,
    execution_context,
):
    context = execution_context

    async def create_twice():
        async with TestSessionFactory() as db:
            first = await create_workflow_execution(
                db,
                organization_id=context["organization_id"],
                workflow_id=context["workflow_id"],
                workflow_version_id=context["workflow_version_id"],
                triggered_by_user_id=context["user_id"],
                input_data={"order_id": 10},
                idempotency_key="test-idempotency-key",
            )
            await db.commit()
            first_id = first.id

        async with TestSessionFactory() as db:
            second = await create_workflow_execution(
                db,
                organization_id=context["organization_id"],
                workflow_id=context["workflow_id"],
                workflow_version_id=context["workflow_version_id"],
                triggered_by_user_id=context["user_id"],
                input_data={"order_id": 10},
                idempotency_key="test-idempotency-key",
            )
            return first_id, second.id

    first_id, second_id = asyncio.run(create_twice())

    assert first_id == second_id


def test_idempotency_conflict_for_different_input(
    client,
    execution_context,
):
    context = execution_context

    async def create_first():
        async with TestSessionFactory() as db:
            await create_workflow_execution(
                db,
                organization_id=context["organization_id"],
                workflow_id=context["workflow_id"],
                workflow_version_id=context["workflow_version_id"],
                triggered_by_user_id=context["user_id"],
                input_data={"order_id": 10},
                idempotency_key="conflicting-key",
            )
            await db.commit()

    asyncio.run(create_first())

    async def create_second():
        async with TestSessionFactory() as db:
            return await create_workflow_execution(
                db,
                organization_id=context["organization_id"],
                workflow_id=context["workflow_id"],
                workflow_version_id=context["workflow_version_id"],
                triggered_by_user_id=context["user_id"],
                input_data={"order_id": 20},
                idempotency_key="conflicting-key",
            )

    with pytest.raises(IdempotencyConflictError):
        asyncio.run(create_second())


def test_reject_unpublished_workflow_version(
    client,
    execution_context,
):
    context = execution_context

    async def make_draft():
        async with TestSessionFactory() as db:
            version = await db.get(
                WorkflowVersion,
                context["workflow_version_id"],
            )
            version.status = "draft"
            await db.commit()

    asyncio.run(make_draft())

    async def create_execution():
        async with TestSessionFactory() as db:
            return await create_workflow_execution(
                db,
                organization_id=context["organization_id"],
                workflow_id=context["workflow_id"],
                workflow_version_id=context["workflow_version_id"],
                triggered_by_user_id=context["user_id"],
            )

    with pytest.raises(WorkflowVersionNotPublishedError):
        asyncio.run(create_execution())


def test_reject_past_deadline(client, execution_context):
    context = execution_context

    async def create_execution():
        async with TestSessionFactory() as db:
            return await create_workflow_execution(
                db,
                organization_id=context["organization_id"],
                workflow_id=context["workflow_id"],
                workflow_version_id=context["workflow_version_id"],
                triggered_by_user_id=context["user_id"],
                deadline_at=datetime.now(timezone.utc)
                - timedelta(minutes=1),
            )

    with pytest.raises(ValueError, match="deadline_at"):
        asyncio.run(create_execution())


def test_reject_empty_idempotency_key(client, execution_context):
    context = execution_context

    async def create_execution():
        async with TestSessionFactory() as db:
            return await create_workflow_execution(
                db,
                organization_id=context["organization_id"],
                workflow_id=context["workflow_id"],
                workflow_version_id=context["workflow_version_id"],
                triggered_by_user_id=context["user_id"],
                idempotency_key="   ",
            )

    with pytest.raises(ValueError, match="idempotency_key"):
        asyncio.run(create_execution())