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
from orchestrator.schemas.organization import (
    OrganizationCreate,
    OrganizationResponse,
    OrganizationUpdate,
)
from orchestrator.services.organization_service import (
    create_organization,
    get_organization,
    get_user_organizations,
    update_organization,
)


router = APIRouter(
    prefix="/organizations",
    tags=["Organizations"],
)


DbSession = Annotated[AsyncSession, Depends(get_db_session)]
CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


@router.post(
    "",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_organization_endpoint(
    organization_data: OrganizationCreate,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        organization = await create_organization(
            db=db,
            user_id=current_user.user.id,
            organization_data=organization_data,
        )

        await db.commit()

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An organization with this slug already exists.",
        ) from None

    except Exception:
        await db.rollback()
        raise

    return organization


@router.get(
    "",
    response_model=list[OrganizationResponse],
)
async def list_organizations(
    db: DbSession,
    current_user: CurrentUser,
):
    organizations = await get_user_organizations(
        db=db,
        user_id=current_user.user.id,
    )

    return organizations


@router.get(
    "/{organization_id}",
    response_model=OrganizationResponse,
)
async def retrieve_organization(
    organization_id: UUID,
    db: DbSession,
    current_user: CurrentUser,
):
    organization = await get_organization(
        db=db,
        organization_id=organization_id,
        user_id=current_user.user.id,
    )

    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )

    return organization


@router.patch(
    "/{organization_id}",
    response_model=OrganizationResponse,
)
async def modify_organization(
    organization_id: UUID,
    organization_data: OrganizationUpdate,
    db: DbSession,
    current_user: CurrentUser,
):
    try:
        organization = await update_organization(
            db=db,
            organization_id=organization_id,
            user_id=current_user.user.id,
            organization_data=organization_data,
        )

        if organization is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Organization not found or you don't have permission to update it.",
            )

        await db.commit()

    except HTTPException:
        await db.rollback()
        raise

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An organization with this slug already exists.",
        ) from None

    except Exception:
        await db.rollback()
        raise

    return organization