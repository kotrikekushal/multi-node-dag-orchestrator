
"""Services for creating workflow executions."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.execution_event import ExecutionEvent
from orchestrator.db.models.node_execution import NodeExecution
from orchestrator.db.models.outbox_event import OutboxEvent
from orchestrator.db.models.workflow import Workflow
from orchestrator.db.models.workflow_execution import WorkflowExecution
from orchestrator.db.models.workflow_version import WorkflowVersion


class ExecutionServiceError(Exception):
    """Base exception for workflow execution service errors."""


class WorkflowNotFoundError(ExecutionServiceError):
    """Raised when the workflow does not exist in the organization."""


class WorkflowVersionNotFoundError(ExecutionServiceError):
    """Raised when the requested workflow version does not exist."""


class WorkflowVersionNotPublishedError(ExecutionServiceError):
    """Raised when attempting to execute an unpublished workflow version."""


class IdempotencyConflictError(ExecutionServiceError):
    """Raised when an idempotency key is reused with different input."""


def _canonical_json(value: Any) -> str:
    """Return deterministic JSON for hashing request data."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _request_hash(
    *,
    workflow_id: UUID,
    workflow_version_id: UUID,
    input_data: dict[str, Any],
    trigger_type: str,
    failure_policy: str,
) -> str:
    """Create a stable hash representing an execution request."""
    payload = {
        "workflow_id": str(workflow_id),
        "workflow_version_id": str(workflow_version_id),
        "input_data": input_data,
        "trigger_type": trigger_type,
        "failure_policy": failure_policy,
    }

    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


async def _get_existing_idempotent_execution(
    db: AsyncSession,
    *,
    organization_id: UUID,
    idempotency_key: str,
    request_hash: str,
) -> WorkflowExecution | None:
    """Return an existing execution when the request is an exact retry."""
    statement = select(WorkflowExecution).where(
        WorkflowExecution.organization_id == organization_id,
        WorkflowExecution.idempotency_key == idempotency_key,
    )

    result = await db.execute(statement)
    execution = result.scalar_one_or_none()

    if execution is None:
        return None

    if execution.request_hash != request_hash:
        raise IdempotencyConflictError(
            "The idempotency key has already been used for a different request."
        )

    return execution


async def create_workflow_execution(
    db: AsyncSession,
    *,
    organization_id: UUID,
    workflow_id: UUID,
    workflow_version_id: UUID,
    triggered_by_user_id: UUID | None,
    input_data: dict[str, Any] | None = None,
    trigger_type: str = "MANUAL",
    failure_policy: str = "FAIL_FAST",
    idempotency_key: str | None = None,
    deadline_at: datetime | None = None,
) -> WorkflowExecution:
    """
    Create a workflow execution and its initial node execution records.

    The caller owns the transaction and must commit or roll it back.
    This service only flushes database changes.
    """
    normalized_input = input_data or {}

    if deadline_at is not None:
        if deadline_at.tzinfo is None:
            raise ValueError("deadline_at must be timezone-aware.")

        if deadline_at <= datetime.now(timezone.utc):
            raise ValueError("deadline_at must be in the future.")

    request_hash = _request_hash(
        workflow_id=workflow_id,
        workflow_version_id=workflow_version_id,
        input_data=normalized_input,
        trigger_type=trigger_type,
        failure_policy=failure_policy,
    )

    if idempotency_key is not None:
        if not idempotency_key.strip():
            raise ValueError("idempotency_key cannot be empty.")

        existing = await _get_existing_idempotent_execution(
            db,
            organization_id=organization_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )

        if existing is not None:
            return existing

    workflow_statement = (
        select(Workflow)
        .where(
            Workflow.id == workflow_id,
            Workflow.organization_id == organization_id,
        )
        .with_for_update()
    )

    workflow_result = await db.execute(workflow_statement)
    workflow = workflow_result.scalar_one_or_none()

    if workflow is None:
        raise WorkflowNotFoundError("Workflow not found.")

    version_statement = select(WorkflowVersion).where(
        WorkflowVersion.id == workflow_version_id,
        WorkflowVersion.workflow_id == workflow_id,
    )

    version_result = await db.execute(version_statement)
    workflow_version = version_result.scalar_one_or_none()

    if workflow_version is None:
        raise WorkflowVersionNotFoundError("Workflow version not found.")

    if workflow_version.status != "published":
        raise WorkflowVersionNotPublishedError(
            "Only published workflow versions can be executed."
        )

    definition = workflow_version.definition

    if not isinstance(definition, dict):
        raise ValueError("Stored workflow definition is invalid.")

    nodes = definition.get("nodes")

    if not isinstance(nodes, list) or not nodes:
        raise ValueError("Workflow must contain at least one node.")

    execution = WorkflowExecution(
        id=uuid4(),
        organization_id=organization_id,
        workflow_id=workflow_id,
        workflow_version_id=workflow_version_id,
        triggered_by_user_id=triggered_by_user_id,
        status="PENDING",
        trigger_type=trigger_type,
        failure_policy=failure_policy,
        input_data=normalized_input,
        idempotency_key=idempotency_key,
        request_hash=request_hash if idempotency_key is not None else None,
        correlation_id=uuid4(),
        deadline_at=deadline_at,
    )

    db.add(execution)
    await db.flush()

    node_executions: list[NodeExecution] = []

    for node in nodes:
        node_execution = NodeExecution(
            id=uuid4(),
            execution_id=execution.id,
            node_id=node["node_id"],
            node_name=node["name"],
            task_type=node["task_type"],
            status="PENDING",
            config=node.get("config", {}),
            dependencies=node.get("dependencies", []),
            timeout_seconds=node.get("timeout_seconds", 300),
            max_retries=node.get("max_retries", 3),
        )

        node_executions.append(node_execution)

    db.add_all(node_executions)
    await db.flush()

    event = ExecutionEvent(
        id=uuid4(),
        execution_id=execution.id,
        sequence_number=1,
        event_type="EXECUTION_CREATED",
        event_data={
            "workflow_id": str(workflow_id),
            "workflow_version_id": str(workflow_version_id),
            "node_count": len(node_executions),
        },
    )

    outbox_event = OutboxEvent(
        id=uuid4(),
        event_type="EXECUTION_CREATED",
        aggregate_type="workflow_execution",
        aggregate_id=execution.id,
        payload={
            "execution_id": str(execution.id),
            "organization_id": str(organization_id),
            "correlation_id": str(execution.correlation_id),
        },
        status="PENDING",
    )

    db.add_all([event, outbox_event])
    await db.flush()

    return execution
