
from collections import deque

from orchestrator.schemas.workflow_definition import WorkflowDefinition


def validate_workflow_dag(
    workflow: WorkflowDefinition,
) -> list[str]:
    nodes = workflow.nodes

    node_ids = {node.node_id for node in nodes}
    in_degree = {node.node_id: 0 for node in nodes}
    adjacency_list: dict[str, list[str]] = {
        node.node_id: [] for node in nodes
    }

    errors: list[str] = []

    for node in nodes:
        for dependency in node.dependencies:
            if dependency not in node_ids:
                errors.append(
                    f"Node '{node.node_id}' depends on "
                    f"unknown node '{dependency}'."
                )
                continue

            if dependency == node.node_id:
                errors.append(
                    f"Node '{node.node_id}' cannot depend on itself."
                )
                continue

            adjacency_list[dependency].append(node.node_id)
            in_degree[node.node_id] += 1

    if errors:
        return errors

    queue = deque(
        node_id
        for node_id, degree in in_degree.items()
        if degree == 0
    )

    processed_count = 0

    while queue:
        current_node = queue.popleft()
        processed_count += 1

        for dependent_node in adjacency_list[current_node]:
            in_degree[dependent_node] -= 1

            if in_degree[dependent_node] == 0:
                queue.append(dependent_node)

    if processed_count != len(nodes):
        errors.append("Workflow contains a circular dependency.")

    return errors
