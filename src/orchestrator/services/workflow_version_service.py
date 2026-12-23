
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.workflow import Workflow
from orchestrator.db.models.workflow_version import WorkflowVersion
from orchestrator.schemas.workflow_definition import WorkflowDefinition
from orchestrator.schemas.workflow_validator import validate_workflow_dag
from orchestrator.services.workflow_service import verify_workflow_access


async def create_workflow_version(
    db: AsyncSession,
    organization_id: UUID,
    workflow_id: UUID,
    user_id: UUID,
    definition: WorkflowDefinition,
) -> WorkflowVersion:
    """Create a new immutable workflow version."""

    await verify_workflow_access(
        db,
        organization_id,
        user_id,
        ("admin", "operator"),
    )

    result = await db.execute(
        select(Workflow)
        .where(
            Workflow.id == workflow_id,
            Workflow.organization_id == organization_id,
        )
        .with_for_update()
    )

    workflow = result.scalar_one_or_none()

    if workflow is None:
        raise ValueError("Workflow not found")

    if workflow.status == "archived":
        raise ValueError(
            "Cannot create a version for an archived workflow"
        )

    errors = validate_workflow_dag(definition)

    if errors:
        raise ValueError(
            "Invalid workflow DAG: " + "; ".join(errors)
        )

    current_version_result = await db.execute(
        select(func.max(WorkflowVersion.version_number)).where(
            WorkflowVersion.workflow_id == workflow_id
        )
    )

    current_version = current_version_result.scalar_one()
    next_version = (current_version or 0) + 1

    version = WorkflowVersion(
        workflow_id=workflow_id,
        version_number=next_version,
        definition=definition.model_dump(mode="json"),
        created_by=user_id,
    )

    db.add(version)

    await db.flush()
    await db.refresh(version)

    return version


async def get_workflow_version(
    db: AsyncSession,
    organization_id: UUID,
    workflow_id: UUID,
    version_id: UUID,
    user_id: UUID,
) -> WorkflowVersion:
    """Retrieve a specific workflow version."""

    await verify_workflow_access(
        db,
        organization_id,
        user_id,
        ("admin", "operator", "viewer"),
    )

    result = await db.execute(
        select(WorkflowVersion)
        .join(
            Workflow,
            WorkflowVersion.workflow_id == Workflow.id,
        )
        .where(
            WorkflowVersion.id == version_id,
            WorkflowVersion.workflow_id == workflow_id,
            Workflow.organization_id == organization_id,
        )
    )

    version = result.scalar_one_or_none()

    if version is None:
        raise ValueError("Workflow version not found")

    return version


async def list_workflow_versions(
    db: AsyncSession,
    organization_id: UUID,
    workflow_id: UUID,
    user_id: UUID,
    offset: int = 0,
    limit: int = 50,
) -> list[WorkflowVersion]:
    """List versions belonging to a workflow."""

    await verify_workflow_access(
        db,
        organization_id,
        user_id,
        ("admin", "operator", "viewer"),
    )

    workflow_result = await db.execute(
        select(Workflow.id).where(
            Workflow.id == workflow_id,
            Workflow.organization_id == organization_id,
        )
    )

    if workflow_result.scalar_one_or_none() is None:
        raise ValueError("Workflow not found")

    result = await db.execute(
        select(WorkflowVersion)
        .where(
            WorkflowVersion.workflow_id == workflow_id,
        )
        .order_by(WorkflowVersion.version_number.desc())
        .offset(offset)
        .limit(limit)
    )

    return list(result.scalars().all())


async def publish_workflow_version(
    db: AsyncSession,
    organization_id: UUID,
    workflow_id: UUID,
    version_id: UUID,
    user_id: UUID,
) -> WorkflowVersion:
    """Publish a validated workflow version."""

    await verify_workflow_access(
        db,
        organization_id,
        user_id,
        ("admin", "operator"),
    )

    workflow_result = await db.execute(
        select(Workflow)
        .where(
            Workflow.id == workflow_id,
            Workflow.organization_id == organization_id,
        )
        .with_for_update()
    )

    workflow = workflow_result.scalar_one_or_none()

    if workflow is None:
        raise ValueError("Workflow not found")

    if workflow.status == "archived":
        raise ValueError("Archived workflows cannot be published")

    version_result = await db.execute(
        select(WorkflowVersion)
        .where(
            WorkflowVersion.id == version_id,
            WorkflowVersion.workflow_id == workflow_id,
        )
        .with_for_update()
    )

    version = version_result.scalar_one_or_none()

    if version is None:
        raise ValueError("Workflow version not found")

    if version.status == "published":
        raise ValueError("Workflow version is already published")

    definition = WorkflowDefinition.model_validate(
        version.definition
    )

    errors = validate_workflow_dag(definition)

    if errors:
        raise ValueError(
            "Invalid workflow DAG: " + "; ".join(errors)
        )

    version.status = "published"
    version.published_at = datetime.now(UTC)

    workflow.status = "active"

    await db.flush()
    await db.refresh(version)

    return version
