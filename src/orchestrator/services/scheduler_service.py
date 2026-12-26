
"""Services for scheduling eligible workflow nodes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.node_execution import NodeExecution
from orchestrator.db.models.outbox_event import OutboxEvent
from orchestrator.db.models.workflow_execution import WorkflowExecution


class SchedulerServiceError(Exception):
    """Base exception for scheduler service errors."""


class WorkflowExecutionNotFoundError(SchedulerServiceError):
    """Raised when the requested workflow execution does not exist."""


class InvalidWorkflowExecutionStateError(SchedulerServiceError):
    """Raised when the workflow execution cannot be scheduled."""


class InvalidNodeDependenciesError(SchedulerServiceError):
    """Raised when a node contains invalid dependency information."""


async def _get_execution_for_scheduling(
    db: AsyncSession,
    *,
    execution_id: UUID,
) -> WorkflowExecution:
    """Retrieve and lock a workflow execution."""

    statement = (
        select(WorkflowExecution)
        .where(WorkflowExecution.id == execution_id)
        .with_for_update()
    )

    result = await db.execute(statement)
    execution = result.scalar_one_or_none()

    if execution is None:
        raise WorkflowExecutionNotFoundError(
            "Workflow execution not found."
        )

    if execution.status not in {"PENDING", "RUNNING"}:
        raise InvalidWorkflowExecutionStateError(
            f"Execution in {execution.status} state cannot be scheduled."
        )

    return execution


def _validate_dependencies(
    node: NodeExecution,
    node_ids: set[str],
) -> list[str]:
    """Validate and normalize a node's dependency identifiers."""

    dependencies: Any = node.dependencies

    if not isinstance(dependencies, list):
        raise InvalidNodeDependenciesError(
            f"Dependencies for node {node.node_id} must be a list."
        )

    if any(not isinstance(item, str) or not item for item in dependencies):
        raise InvalidNodeDependenciesError(
            f"Node {node.node_id} contains an invalid dependency identifier."
        )

    if len(dependencies) != len(set(dependencies)):
        raise InvalidNodeDependenciesError(
            f"Node {node.node_id} contains duplicate dependencies."
        )

    if node.node_id in dependencies:
        raise InvalidNodeDependenciesError(
            f"Node {node.node_id} cannot depend on itself."
        )

    unknown_dependencies = set(dependencies) - node_ids

    if unknown_dependencies:
        raise InvalidNodeDependenciesError(
            f"Node {node.node_id} references unknown dependencies: "
            f"{sorted(unknown_dependencies)}."
        )

    return dependencies


async def schedule_ready_nodes(
    db: AsyncSession,
    *,
    execution_id: UUID,
    batch_size: int = 100,
) -> list[NodeExecution]:
    """
    Identify eligible nodes and atomically prepare their dispatch events.

    A node is eligible when:
    - It is PENDING and all dependencies have succeeded.
    - Or it is RETRY_WAIT and its retry time has arrived.

    The caller owns the transaction and must commit or roll it back.
    """

    if not 1 <= batch_size <= 1000:
        raise ValueError("batch_size must be between 1 and 1000.")

    execution = await _get_execution_for_scheduling(
        db,
        execution_id=execution_id,
    )

    now = datetime.now(timezone.utc)

    # Retrieve all nodes to evaluate their dependencies.
    all_nodes_statement = select(NodeExecution).where(
        NodeExecution.execution_id == execution_id
    )

    all_nodes_result = await db.execute(all_nodes_statement)
    all_nodes = list(all_nodes_result.scalars().all())

    node_ids = {node.node_id for node in all_nodes}

    nodes_by_id = {
        node.node_id: node
        for node in all_nodes
    }

    # Validate dependency references before scheduling.
    dependencies_by_node: dict[str, list[str]] = {}

    for node in all_nodes:
        dependencies_by_node[node.node_id] = _validate_dependencies(
            node,
            node_ids,
        )

    # Find pending nodes and retries whose delay has expired.
    candidates_statement = (
        select(NodeExecution)
        .where(
            NodeExecution.execution_id == execution_id,
            (
                (NodeExecution.status == "PENDING")
                | (
                    (NodeExecution.status == "RETRY_WAIT")
                    & (NodeExecution.next_retry_at <= now)
                )
            ),
        )
        .order_by(NodeExecution.created_at, NodeExecution.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    candidates_result = await db.execute(candidates_statement)
    candidates = list(candidates_result.scalars().all())

    scheduled_nodes: list[NodeExecution] = []

    for node in candidates:
        dependencies = dependencies_by_node[node.node_id]

        # A node with no dependencies is immediately eligible.
        # Otherwise, every dependency must have succeeded.
        dependencies_succeeded = all(
            nodes_by_id[dependency].status == "SUCCEEDED"
            for dependency in dependencies
        )

        if not dependencies_succeeded:
            continue

        # Move the node into READY state.
        node.status = "READY"
        node.next_retry_at = None

        # Prepare a reliable dispatch event in the same transaction.
        outbox_event = OutboxEvent(
            id=uuid4(),
            event_type="NODE_READY",
            aggregate_type="node_execution",
            aggregate_id=node.id,
            payload={
                "execution_id": str(execution.id),
                "node_execution_id": str(node.id),
                "node_id": node.node_id,
                "organization_id": str(execution.organization_id),
                "correlation_id": str(execution.correlation_id),
            },
            status="PENDING",
        )

        db.add(outbox_event)
        scheduled_nodes.append(node)

    if scheduled_nodes and execution.status == "PENDING":
        execution.status = "RUNNING"
        execution.started_at = execution.started_at or now

    await db.flush()

    return scheduled_nodes
