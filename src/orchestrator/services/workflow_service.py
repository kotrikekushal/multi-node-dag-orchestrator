
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.organization import Organization
from orchestrator.db.models.organization_membership import OrganizationMembership
from orchestrator.db.models.workflow import Workflow
from orchestrator.schemas.workflow import WorkflowCreate, WorkflowUpdate


async def verify_workflow_access(
    db: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    allowed_roles: tuple[str, ...],
) -> OrganizationMembership:
    """Verify active organization membership and allowed role."""

    result = await db.execute(
        select(OrganizationMembership)
        .join(
            Organization,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
            OrganizationMembership.role.in_(allowed_roles),
            Organization.is_active.is_(True),
        )
    )

    membership = result.scalar_one_or_none()

    if membership is None:
        raise ValueError(
            "You do not have permission to access this organization"
        )

    return membership


async def create_workflow(
    db: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    data: WorkflowCreate,
) -> Workflow:
    """Create a workflow inside an organization."""

    await verify_workflow_access(
        db,
        organization_id,
        user_id,
        ("admin", "operator"),
    )

    workflow = Workflow(
        organization_id=organization_id,
        name=data.name,
        description=data.description,
        created_by=user_id,
    )

    db.add(workflow)

    await db.flush()
    await db.refresh(workflow)

    return workflow


async def get_workflow(
    db: AsyncSession,
    organization_id: UUID,
    workflow_id: UUID,
    user_id: UUID,
) -> Workflow:
    """Retrieve a workflow belonging to an organization."""

    await verify_workflow_access(
        db,
        organization_id,
        user_id,
        ("admin", "operator", "viewer"),
    )

    result = await db.execute(
        select(Workflow).where(
            Workflow.id == workflow_id,
            Workflow.organization_id == organization_id,
        )
    )

    workflow = result.scalar_one_or_none()

    if workflow is None:
        raise ValueError("Workflow not found")

    return workflow


async def list_workflows(
    db: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    offset: int = 0,
    limit: int = 50,
) -> list[Workflow]:
    """List workflows belonging to an organization."""

    await verify_workflow_access(
        db,
        organization_id,
        user_id,
        ("admin", "operator", "viewer"),
    )

    result = await db.execute(
        select(Workflow)
        .where(
            Workflow.organization_id == organization_id,
        )
        .order_by(
            Workflow.created_at.desc(),
            Workflow.id,
        )
        .offset(offset)
        .limit(limit)
    )

    return list(result.scalars().all())


async def update_workflow(
    db: AsyncSession,
    organization_id: UUID,
    workflow_id: UUID,
    user_id: UUID,
    data: WorkflowUpdate,
) -> Workflow:
    """Update workflow metadata."""

    await verify_workflow_access(
        db,
        organization_id,
        user_id,
        ("admin", "operator"),
    )

    update_data = data.model_dump(exclude_unset=True)

    if not update_data:
        raise ValueError("At least one field must be provided")

    if "name" in update_data and update_data["name"] is None:
        raise ValueError("Workflow name cannot be null")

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
        raise ValueError("Archived workflows cannot be updated")

    for field, value in update_data.items():
        setattr(workflow, field, value)

    await db.flush()
    await db.refresh(workflow)

    return workflow


async def archive_workflow(
    db: AsyncSession,
    organization_id: UUID,
    workflow_id: UUID,
    user_id: UUID,
) -> Workflow:
    """Archive a workflow without deleting its history."""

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
        raise ValueError("Workflow is already archived")

    workflow.status = "archived"

    await db.flush()
    await db.refresh(workflow)

    return workflow
