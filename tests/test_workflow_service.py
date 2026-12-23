
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from orchestrator.db.models.workflow import Workflow
from orchestrator.schemas.workflow import WorkflowCreate, WorkflowUpdate
from orchestrator.services import workflow_service


@pytest.fixture
def identifiers():
    return {
        "organization_id": uuid4(),
        "user_id": uuid4(),
        "workflow_id": uuid4(),
    }


@pytest.fixture
def mock_db():
    db = AsyncMock()
    db.add = MagicMock()
    return db


@pytest.fixture
def mock_access(monkeypatch):
    access = AsyncMock()
    monkeypatch.setattr(
        workflow_service,
        "verify_workflow_access",
        access,
    )
    return access


@pytest.mark.asyncio
async def test_create_workflow(
    mock_db,
    mock_access,
    identifiers,
):
    data = WorkflowCreate(
        name="Data Processing",
        description="Process customer data",
    )

    workflow = await workflow_service.create_workflow(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        user_id=identifiers["user_id"],
        data=data,
    )

    assert isinstance(workflow, Workflow)
    assert workflow.name == "Data Processing"
    assert workflow.description == "Process customer data"
    assert workflow.organization_id == identifiers["organization_id"]
    assert workflow.created_by == identifiers["user_id"]

    mock_access.assert_awaited_once()
    mock_db.add.assert_called_once_with(workflow)
    mock_db.flush.assert_awaited_once()
    mock_db.refresh.assert_awaited_once_with(workflow)


@pytest.mark.asyncio
async def test_get_workflow(
    mock_db,
    mock_access,
    identifiers,
):
    expected_workflow = Workflow(
        organization_id=identifiers["organization_id"],
        name="Data Processing",
        description="Test workflow",
        created_by=identifiers["user_id"],
    )

    result = MagicMock()
    result.scalar_one_or_none.return_value = expected_workflow
    mock_db.execute.return_value = result

    workflow = await workflow_service.get_workflow(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        workflow_id=identifiers["workflow_id"],
        user_id=identifiers["user_id"],
    )

    assert workflow is expected_workflow
    mock_access.assert_awaited_once()
    mock_db.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_nonexistent_workflow(
    mock_db,
    mock_access,
    identifiers,
):
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = result

    with pytest.raises(ValueError, match="Workflow not found"):
        await workflow_service.get_workflow(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            workflow_id=identifiers["workflow_id"],
            user_id=identifiers["user_id"],
        )


@pytest.mark.asyncio
async def test_list_workflows(
    mock_db,
    mock_access,
    identifiers,
):
    expected_workflows = [
        Workflow(
            organization_id=identifiers["organization_id"],
            name="Workflow A",
            created_by=identifiers["user_id"],
        ),
        Workflow(
            organization_id=identifiers["organization_id"],
            name="Workflow B",
            created_by=identifiers["user_id"],
        ),
    ]

    result = MagicMock()
    result.scalars.return_value.all.return_value = expected_workflows
    mock_db.execute.return_value = result

    workflows = await workflow_service.list_workflows(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        user_id=identifiers["user_id"],
        offset=0,
        limit=50,
    )

    assert len(workflows) == 2
    assert workflows[0].name == "Workflow A"
    assert workflows[1].name == "Workflow B"

    mock_access.assert_awaited_once()
    mock_db.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_workflow(
    mock_db,
    mock_access,
    identifiers,
):
    existing_workflow = Workflow(
        organization_id=identifiers["organization_id"],
        name="Old Name",
        description="Old description",
        created_by=identifiers["user_id"],
    )

    existing_workflow.status = "draft"

    result = MagicMock()
    result.scalar_one_or_none.return_value = existing_workflow
    mock_db.execute.return_value = result

    data = WorkflowUpdate(
        name="Updated Name",
        description="Updated description",
    )

    workflow = await workflow_service.update_workflow(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        workflow_id=identifiers["workflow_id"],
        user_id=identifiers["user_id"],
        data=data,
    )

    assert workflow.name == "Updated Name"
    assert workflow.description == "Updated description"

    mock_db.flush.assert_awaited_once()
    mock_db.refresh.assert_awaited_once_with(workflow)


@pytest.mark.asyncio
async def test_update_workflow_without_fields(
    mock_db,
    mock_access,
    identifiers,
):
    data = WorkflowUpdate()

    with pytest.raises(
        ValueError,
        match="At least one field must be provided",
    ):
        await workflow_service.update_workflow(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            workflow_id=identifiers["workflow_id"],
            user_id=identifiers["user_id"],
            data=data,
        )

    mock_db.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_archive_workflow(
    mock_db,
    mock_access,
    identifiers,
):
    existing_workflow = Workflow(
        organization_id=identifiers["organization_id"],
        name="Data Processing",
        created_by=identifiers["user_id"],
    )

    existing_workflow.status = "draft"

    result = MagicMock()
    result.scalar_one_or_none.return_value = existing_workflow
    mock_db.execute.return_value = result

    workflow = await workflow_service.archive_workflow(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        workflow_id=identifiers["workflow_id"],
        user_id=identifiers["user_id"],
    )

    assert workflow.status == "archived"

    mock_db.flush.assert_awaited_once()
    mock_db.refresh.assert_awaited_once_with(workflow)


@pytest.mark.asyncio
async def test_cannot_update_archived_workflow(
    mock_db,
    mock_access,
    identifiers,
):
    archived_workflow = Workflow(
        organization_id=identifiers["organization_id"],
        name="Archived Workflow",
        created_by=identifiers["user_id"],
    )

    archived_workflow.status = "archived"

    result = MagicMock()
    result.scalar_one_or_none.return_value = archived_workflow
    mock_db.execute.return_value = result

    data = WorkflowUpdate(name="New Name")

    with pytest.raises(
        ValueError,
        match="Archived workflows cannot be updated",
    ):
        await workflow_service.update_workflow(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            workflow_id=identifiers["workflow_id"],
            user_id=identifiers["user_id"],
            data=data,
        )

    mock_db.flush.assert_not_awaited()


@pytest.mark.asyncio
async def test_verify_workflow_access_denied(
    mock_db,
    identifiers,
):
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = result

    with pytest.raises(
        ValueError,
        match="You do not have permission to access this organization",
    ):
        await workflow_service.verify_workflow_access(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            user_id=identifiers["user_id"],
            allowed_roles=("admin", "operator"),
        )
