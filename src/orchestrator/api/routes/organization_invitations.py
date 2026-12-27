
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import (
    AuthenticatedUser,
    get_current_user,
)
from orchestrator.core.database import get_db_session
from orchestrator.db.models.organization_invitation import OrganizationInvitation
from orchestrator.schemas.organization import OrganizationMembershipResponse
from orchestrator.schemas.organization_invitation import (
    OrganizationInvitationAccept,
    OrganizationInvitationCreate,
    OrganizationInvitationCreatedResponse,
    OrganizationInvitationResponse,
)
from orchestrator.services.organization_invitation_service import (
    accept_organization_invitation as accept_invitation_service,
)
from orchestrator.services.organization_invitation_service import (
    create_organization_invitation as create_invitation_service,
)
from orchestrator.services.organization_invitation_service import (
    get_organization_invitations as get_invitations_service,
)
from orchestrator.services.organization_invitation_service import (
    revoke_organization_invitation as revoke_invitation_service,
)

router = APIRouter(
    prefix="/organizations/{organization_id}/invitations",
    tags=["Organization Invitations"],
)

DbSession = Annotated[AsyncSession, Depends(get_db_session)]
CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


def invitation_error(error: ValueError) -> HTTPException:
    message = str(error)

    if "not found" in message.lower():
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=message,
        )

    if "access required" in message.lower():
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=message,
        )

    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=message,
    )


# 1. Create invitation
@router.post(
    "",
    response_model=OrganizationInvitationCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_organization_invitation(
    organization_id: UUID,
    invitation_data: OrganizationInvitationCreate,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        invitation, token = await create_invitation_service(
            db=db,
            organization_id=organization_id,
            inviter_user_id=current_user.user.id,
            email=str(invitation_data.email),
            role=invitation_data.role,
        )

        await db.commit()
        await db.refresh(invitation)

        response = OrganizationInvitationResponse.model_validate(
            invitation
        ).model_dump()

        return {
            **response,
            "token": token,
        }

    except ValueError as error:
        await db.rollback()
        raise invitation_error(error) from None

    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending invitation already exists for this email.",
        ) from None

    except Exception:
        await db.rollback()
        raise


# 2. List invitations
@router.get(
    "",
    response_model=list[OrganizationInvitationResponse],
)
async def list_organization_invitations(
    organization_id: UUID,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        return await get_invitations_service(
            db=db,
            organization_id=organization_id,
            admin_user_id=current_user.user.id,
        )

    except ValueError as error:
        raise invitation_error(error) from None


# 3. Accept invitation
@router.post(
    "/accept",
    response_model=OrganizationMembershipResponse,
)
async def accept_organization_invitation(
    organization_id: UUID,
    invitation_data: OrganizationInvitationAccept,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        membership = await accept_invitation_service(
            db=db,
            token=invitation_data.token,
            user_id=current_user.user.id,
        )

        if membership.organization_id != organization_id:
            raise ValueError("Invitation does not belong to this organization.")

        await db.commit()
        await db.refresh(membership)

        return membership

    except ValueError as error:
        await db.rollback()
        raise invitation_error(error) from None

    except Exception:
        await db.rollback()
        raise


# 4. Revoke invitation
@router.patch(
    "/{invitation_id}/revoke",
    response_model=OrganizationInvitationResponse,
)
async def revoke_organization_invitation(
    organization_id: UUID,
    invitation_id: UUID,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        await revoke_invitation_service(
            db=db,
            organization_id=organization_id,
            invitation_id=invitation_id,
            admin_user_id=current_user.user.id,
        )

        invitation = await db.get(
            OrganizationInvitation,
            invitation_id,
        )

        if invitation is None:
            raise ValueError("Invitation not found.")

        await db.commit()
        await db.refresh(invitation)

        return invitation

    except ValueError as error:
        await db.rollback()
        raise invitation_error(error) from None

    except Exception:
        await db.rollback()
        raise