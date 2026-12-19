
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import (
    AuthenticatedUser,
    get_current_user,
)
from orchestrator.core.database import get_db_session
from orchestrator.schemas.organization import (
    OrganizationMembershipResponse,
)
from orchestrator.schemas.organization_memberships import (
    OrganizationMemberReactivate,
    OrganizationMemberRoleUpdate,
)
from orchestrator.services.organization_membership_service import (
    change_member_role,
    get_organization_members,
    reactivate_member,
    remove_member,
    suspend_member,
)


router = APIRouter(
    prefix="/organizations/{organization_id}/members",
    tags=["Organization Memberships"],
)


DbSession = Annotated[AsyncSession, Depends(get_db_session)]
CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


def handle_membership_error(error: ValueError) -> HTTPException:
    message = str(error)

    if "Organization not found" in message:
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=message,
        )

    if "membership not found" in message.lower():
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=message,
        )

    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=message,
    )


@router.get(
    "",
    response_model=list[OrganizationMembershipResponse],
)
async def list_organization_members(
    organization_id: UUID,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        return await get_organization_members(
            db=db,
            organization_id=organization_id,
            requester_user_id=current_user.user.id,
        )

    except ValueError as error:
        raise handle_membership_error(error) from None


@router.patch(
    "/{user_id}/role",
    response_model=OrganizationMembershipResponse,
)
async def update_member_role(
    organization_id: UUID,
    user_id: UUID,
    role_data: OrganizationMemberRoleUpdate,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        membership = await change_member_role(
            db=db,
            organization_id=organization_id,
            admin_user_id=current_user.user.id,
            target_user_id=user_id,
            new_role=role_data.role,
        )

        await db.commit()
        return membership

    except ValueError as error:
        await db.rollback()
        raise handle_membership_error(error) from None

    except Exception:
        await db.rollback()
        raise


@router.patch(
    "/{user_id}/suspend",
    response_model=OrganizationMembershipResponse,
)
async def suspend_organization_member(
    organization_id: UUID,
    user_id: UUID,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        membership = await suspend_member(
            db=db,
            organization_id=organization_id,
            admin_user_id=current_user.user.id,
            target_user_id=user_id,
        )

        await db.commit()
        return membership

    except ValueError as error:
        await db.rollback()
        raise handle_membership_error(error) from None

    except Exception:
        await db.rollback()
        raise


@router.delete(
    "/{user_id}",
    response_model=OrganizationMembershipResponse,
)
async def remove_organization_member(
    organization_id: UUID,
    user_id: UUID,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        membership = await remove_member(
            db=db,
            organization_id=organization_id,
            admin_user_id=current_user.user.id,
            target_user_id=user_id,
        )

        await db.commit()
        return membership

    except ValueError as error:
        await db.rollback()
        raise handle_membership_error(error) from None

    except Exception:
        await db.rollback()
        raise


@router.patch(
    "/{user_id}/reactivate",
    response_model=OrganizationMembershipResponse,
)
async def reactivate_organization_member(
    organization_id: UUID,
    user_id: UUID,
    db: DbSession,
    current_user: CurrentUser,
    reactivation_data: OrganizationMemberReactivate | None = None,
):
    try:
        membership = await reactivate_member(
            db=db,
            organization_id=organization_id,
            admin_user_id=current_user.user.id,
            target_user_id=user_id,
            new_role=(
                reactivation_data.role
                if reactivation_data is not None
                else None
            ),
        )

        await db.commit()
        return membership

    except ValueError as error:
        await db.rollback()
        raise handle_membership_error(error) from None

    except Exception:
        await db.rollback()
        raise
