
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from orchestrator.api.dependencies import get_current_user
from orchestrator.core.database import get_db_session
from orchestrator.db.models.user import User
from orchestrator.schemas.workflow import (
    WorkflowCreate,
    WorkflowResponse,
    WorkflowUpdate,
)
from orchestrator.services.workflow_service import (
    archive_workflow,
    create_workflow,
    get_workflow,
    list_workflows,
    update_workflow,
)

router = APIRouter(
    prefix="/organizations/{organization_id}/workflows",
    tags=["Workflows"],
)


@router.post(
    "",
    response_model=WorkflowResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_workflow_endpoint(
    organization_id: UUID,
    data: WorkflowCreate,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        workflow = await create_workflow(
            db=db,
            organization_id=organization_id,
            user_id=current_user.user.id,
            data=data,
        )

        await db.commit()
        await db.refresh(workflow)

        return workflow

    except ValueError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except Exception:
        await db.rollback()
        raise


@router.get(
    "",
    response_model=list[WorkflowResponse],
)
async def list_workflows_endpoint(
    organization_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        workflows = await list_workflows(
            db=db,
            organization_id=organization_id,
            user_id=current_user.user.id,
            offset=offset,
            limit=limit,
        )

        return workflows

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


@router.get(
    "/{workflow_id}",
    response_model=WorkflowResponse,
)
async def get_workflow_endpoint(
    organization_id: UUID,
    workflow_id: UUID,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        workflow = await get_workflow(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            user_id=current_user.user.id,
        )

        return workflow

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


@router.patch(
    "/{workflow_id}",
    response_model=WorkflowResponse,
)
async def update_workflow_endpoint(
    organization_id: UUID,
    workflow_id: UUID,
    data: WorkflowUpdate,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        workflow = await update_workflow(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            user_id=current_user.user.id,
            data=data,
        )

        await db.commit()
        await db.refresh(workflow)

        return workflow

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


@router.delete(
    "/{workflow_id}",
    response_model=WorkflowResponse,
)
async def archive_workflow_endpoint(
    organization_id: UUID,
    workflow_id: UUID,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    try:
        workflow = await archive_workflow(
            db=db,
            organization_id=organization_id,
            workflow_id=workflow_id,
            user_id=current_user.user.id,
        )

        await db.commit()
        await db.refresh(workflow)

        return workflow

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
