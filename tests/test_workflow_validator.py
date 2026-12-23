
import pytest
from pydantic import ValidationError

from orchestrator.schemas.workflow_definition import WorkflowDefinition
from orchestrator.schemas.workflow_validator import validate_workflow_dag


def create_node(
    node_id: str,
    dependencies: list[str] | None = None,
) -> dict:
    return {
        "node_id": node_id,
        "name": f"Node {node_id}",
        "task_type": "test.task",
        "config": {},
        "dependencies": dependencies or [],
        "timeout_seconds": 300,
        "max_retries": 3,
    }


def create_workflow(nodes: list[dict]) -> WorkflowDefinition:
    return WorkflowDefinition(
        name="Test Workflow",
        description="Workflow for DAG validation tests",
        nodes=nodes,
    )


def test_valid_linear_dag():
    workflow = create_workflow(
        [
            create_node("A"),
            create_node("B", ["A"]),
            create_node("C", ["B"]),
        ]
    )

    errors = validate_workflow_dag(workflow)

    assert errors == []


def test_valid_parallel_dag():
    workflow = create_workflow(
        [
            create_node("A"),
            create_node("B", ["A"]),
            create_node("C", ["A"]),
            create_node("D", ["B", "C"]),
        ]
    )

    errors = validate_workflow_dag(workflow)

    assert errors == []


def test_valid_independent_nodes():
    workflow = create_workflow(
        [
            create_node("A"),
            create_node("B"),
            create_node("C"),
        ]
    )

    errors = validate_workflow_dag(workflow)

    assert errors == []


def test_unknown_dependency():
    workflow = create_workflow(
        [
            create_node("A"),
            create_node("B", ["UNKNOWN"]),
        ]
    )

    errors = validate_workflow_dag(workflow)

    assert len(errors) == 1
    assert "unknown node 'UNKNOWN'" in errors[0]


def test_self_dependency():
    workflow = create_workflow(
        [
            create_node("A", ["A"]),
        ]
    )

    errors = validate_workflow_dag(workflow)

    assert len(errors) == 1
    assert "cannot depend on itself" in errors[0]


def test_circular_dependency():
    workflow = create_workflow(
        [
            create_node("A", ["C"]),
            create_node("B", ["A"]),
            create_node("C", ["B"]),
        ]
    )

    errors = validate_workflow_dag(workflow)

    assert len(errors) == 1
    assert "circular dependency" in errors[0]


def test_duplicate_node_ids():
    with pytest.raises(
        ValidationError,
        match="Node IDs must be unique",
    ):
        create_workflow(
            [
                create_node("A"),
                create_node("A"),
            ]
        )


def test_duplicate_dependencies():
    with pytest.raises(
        ValidationError,
        match="Duplicate dependencies are not allowed",
    ):
        create_workflow(
            [
                create_node("A"),
                create_node("B", ["A", "A"]),
            ]
        )


def test_empty_workflow_rejected():
    with pytest.raises(ValidationError):
        create_workflow([])


def test_multiple_invalid_dependencies():
    workflow = create_workflow(
        [
            create_node("A", ["MISSING_1"]),
            create_node("B", ["MISSING_2"]),
        ]
    )

    errors = validate_workflow_dag(workflow)

    assert len(errors) == 2
    assert any("MISSING_1" in error for error in errors)
    assert any("MISSING_2" in error for error in errors)
