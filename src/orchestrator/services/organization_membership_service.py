
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.db.models.organization import Organization
from orchestrator.db.models.organization_membership import OrganizationMembership


OrganizationRole = Literal["admin", "operator", "viewer"]


async def _lock_organization_and_verify_admin(
    db: AsyncSession,
    organization_id: UUID,
    admin_user_id: UUID,
) -> Organization:
    result = await db.execute(
        select(Organization)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            Organization.id == organization_id,
            Organization.is_active.is_(True),
            OrganizationMembership.user_id == admin_user_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
        )
        .with_for_update(of=Organization)
    )

    organization = result.scalar_one_or_none()

    if organization is None:
        raise ValueError("Organization not found or admin access required.")

    return organization


async def _get_membership(
    db: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
) -> OrganizationMembership:
    result = await db.execute(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
        )
        .with_for_update()
    )

    membership = result.scalar_one_or_none()

    if membership is None:
        raise ValueError("Organization membership not found.")

    return membership


async def _ensure_another_active_admin_exists(
    db: AsyncSession,
    organization_id: UUID,
    excluded_user_id: UUID,
) -> None:
    result = await db.execute(
        select(func.count())
        .select_from(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
            OrganizationMembership.user_id != excluded_user_id,
        )
    )

    admin_count = result.scalar_one()

    if admin_count == 0:
        raise ValueError(
            "The organization must have at least one active admin."
        )


async def get_organization_members(
    db: AsyncSession,
    organization_id: UUID,
    requester_user_id: UUID,
) -> list[OrganizationMembership]:
    await _lock_organization_and_verify_admin(
        db,
        organization_id,
        requester_user_id,
    )

    result = await db.execute(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
        )
        .order_by(OrganizationMembership.created_at.asc())
    )

    return list(result.scalars().all())


async def change_member_role(
    db: AsyncSession,
    organization_id: UUID,
    admin_user_id: UUID,
    target_user_id: UUID,
    new_role: OrganizationRole,
) -> OrganizationMembership:
    await _lock_organization_and_verify_admin(
        db,
        organization_id,
        admin_user_id,
    )

    if new_role not in ("admin", "operator", "viewer"):
        raise ValueError("Invalid organization role.")

    membership = await _get_membership(
        db,
        organization_id,
        target_user_id,
    )

    if membership.status != "active":
        raise ValueError("Only active members can have their role changed.")

    if membership.role == new_role:
        return membership

    if membership.role == "admin" and new_role != "admin":
        await _ensure_another_active_admin_exists(
            db,
            organization_id,
            target_user_id,
        )

    membership.role = new_role
    await db.flush()
    await db.refresh(membership)

    return membership


async def suspend_member(
    db: AsyncSession,
    organization_id: UUID,
    admin_user_id: UUID,
    target_user_id: UUID,
) -> OrganizationMembership:
    await _lock_organization_and_verify_admin(
        db,
        organization_id,
        admin_user_id,
    )

    membership = await _get_membership(
        db,
        organization_id,
        target_user_id,
    )

    if membership.status != "active":
        raise ValueError("Only active members can be suspended.")

    if membership.role == "admin":
        await _ensure_another_active_admin_exists(
            db,
            organization_id,
            target_user_id,
        )

    membership.status = "suspended"

    await db.flush()
    await db.refresh(membership)

    return membership


async def remove_member(
    db: AsyncSession,
    organization_id: UUID,
    admin_user_id: UUID,
    target_user_id: UUID,
) -> OrganizationMembership:
    await _lock_organization_and_verify_admin(
        db,
        organization_id,
        admin_user_id,
    )

    membership = await _get_membership(
        db,
        organization_id,
        target_user_id,
    )

    if membership.status == "removed":
        raise ValueError("Member has already been removed.")

    if membership.role == "admin" and membership.status == "active":
        await _ensure_another_active_admin_exists(
            db,
            organization_id,
            target_user_id,
        )

    membership.status = "removed"
    membership.removed_at = datetime.now(UTC)

    await db.flush()
    await db.refresh(membership)

    return membership


async def reactivate_member(
    db: AsyncSession,
    organization_id: UUID,
    admin_user_id: UUID,
    target_user_id: UUID,
    new_role: OrganizationRole | None = None,
) -> OrganizationMembership:
    await _lock_organization_and_verify_admin(
        db,
        organization_id,
        admin_user_id,
    )

    membership = await _get_membership(
        db,
        organization_id,
        target_user_id,
    )

    if membership.status != "removed":
        raise ValueError("Only removed members can be reactivated.")

    if new_role is not None:
        if new_role not in ("admin", "operator", "viewer"):
            raise ValueError("Invalid organization role.")

        membership.role = new_role

    membership.status = "active"
    membership.removed_at = None

    await db.flush()
    await db.refresh(membership)

    return membership