
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.organization import Organization
from orchestrator.db.models.organization_membership import OrganizationMembership
from orchestrator.schemas.organization import OrganizationCreate, OrganizationUpdate


async def create_organization(
    db: AsyncSession,
    user_id: UUID,
    organization_data: OrganizationCreate,
) -> Organization:
    organization = Organization(
        name=organization_data.name,
        slug=organization_data.slug,
    )

    db.add(organization)
    await db.flush()

    membership = OrganizationMembership(
        user_id=user_id,
        organization_id=organization.id,
        role="admin",
    )

    db.add(membership)
    await db.flush()

    return organization


async def get_user_organizations(
    db: AsyncSession,
    user_id: UUID,
) -> list[Organization]:
    result = await db.execute(
        select(Organization)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
            Organization.is_active.is_(True),
        )
        .order_by(Organization.name)
    )

    return list(result.scalars().all())


async def get_organization(
    db: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
) -> Organization | None:
    result = await db.execute(
        select(Organization)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            Organization.id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
            Organization.is_active.is_(True),
        )
    )

    return result.scalar_one_or_none()


async def update_organization(
    db: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    organization_data: OrganizationUpdate,
) -> Organization | None:
    result = await db.execute(
        select(Organization)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            Organization.id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
            Organization.is_active.is_(True),
        )
        .with_for_update(of=Organization)
    )

    organization = result.scalar_one_or_none()

    if organization is None:
        return None

    update_data = organization_data.model_dump(exclude_unset=True)

    if "name" in update_data:
        if update_data["name"] is None:
            raise ValueError("Organization name cannot be null.")

        organization.name = update_data["name"]

    await db.flush()
    await db.refresh(organization)

    return organization
