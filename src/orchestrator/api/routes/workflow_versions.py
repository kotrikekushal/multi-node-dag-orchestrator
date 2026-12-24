
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import get_current_user
from orchestrator.core.database import get_db_session
from orchestrator.db.models.user import User
from orchestrator.schemas.workflow_version import (
    WorkflowVersionCreate,
    WorkflowVersionPublishResponse,
    WorkflowVersionResponse,
)
from orchestrator.services.workflow_version_service import (
    create_workflow_version,
    get_workflow_version,
    list_workflow_versions,
    publish_workflow_version,
)

router = APIRouter(
    prefix="/organizations/{organization_id}/workflows/{workflow_id}/versions",
    tags=["Workflow Versions"],
)


@router.post(
    "",
    response_model=WorkflowVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_workflow_version_endpoint(
    organization_id: UUID,
    workflow_id: UUID,
    data: WorkflowVersionCreate,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        version = await create_workflow_version(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            user_id=current_user.user.id,
            definition=data.definition,
        )

        await db.commit()
        await db.refresh(version)

        return version

    except ValueError as exc:
        await db.rollback()

        message = str(exc)

        if message == "Workflow not found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        if message == "You do not have permission to access this organization":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message,
        ) from exc

    except Exception:
        await db.rollback()
        raise


@router.get(
    "",
    response_model=list[WorkflowVersionResponse],
)
async def list_workflow_versions_endpoint(
    organization_id: UUID,
    workflow_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        versions = await list_workflow_versions(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            user_id=current_user.user.id,
            offset=offset,
            limit=limit,
        )

        return versions

    except ValueError as exc:
        message = str(exc)

        if message == "Workflow not found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=message,
        ) from exc


@router.get(
    "/{version_id}",
    response_model=WorkflowVersionResponse,
)
async def get_workflow_version_endpoint(
    organization_id: UUID,
    workflow_id: UUID,
    version_id: UUID,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        version = await get_workflow_version(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            version_id=version_id,
            user_id=current_user.user.id,
        )

        return version

    except ValueError as exc:
        message = str(exc)

        if message == "Workflow version not found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=message,
        ) from exc


@router.post(
    "/{version_id}/publish",
    response_model=WorkflowVersionPublishResponse,
)
async def publish_workflow_version_endpoint(
    organization_id: UUID,
    workflow_id: UUID,
    version_id: UUID,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        version = await publish_workflow_version(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            version_id=version_id,
            user_id=current_user.user.id,
        )

        await db.commit()
        await db.refresh(version)

        return version

    except ValueError as exc:
        await db.rollback()

        message = str(exc)

        if message in ("Workflow not found", "Workflow version not found"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        if message == "You do not have permission to access this organization":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message,
        ) from exc

    except Exception:
        await db.rollback()
        raise


@router.post(
    "/{version_id}/publish",
    response_model=WorkflowVersionPublishResponse,
)
async def publish_workflow_version_endpoint(
    organization_id: UUID,
    workflow_id: UUID,
    version_id: UUID,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        version = await publish_workflow_version(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            version_id=version_id,
            user_id=current_user.user.id,
        )

        await db.commit()
        await db.refresh(version)

        return version

    except ValueError as exc:
        await db.rollback()

        message = str(exc)

        if message in ("Workflow not found", "Workflow version not found"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        if message == "You do not have permission to access this organization":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message,
        ) from exc

    except Exception:
        await db.rollback()
        raise