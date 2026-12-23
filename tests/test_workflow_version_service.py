
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from orchestrator.db.models.workflow import Workflow
from orchestrator.db.models.workflow_version import WorkflowVersion
from orchestrator.schemas.workflow_definition import WorkflowDefinition
from orchestrator.services import workflow_version_service


@pytest.fixture
def identifiers():
    return {
        "organization_id": uuid4(),
        "workflow_id": uuid4(),
        "version_id": uuid4(),
        "user_id": uuid4(),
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
        workflow_version_service,
        "verify_workflow_access",
        access,
    )
    return access


@pytest.fixture
def valid_definition():
    return WorkflowDefinition(
        name="Data Processing",
        description="Test workflow",
        nodes=[
            {
                "node_id": "extract",
                "name": "Extract",
                "task_type": "data.extract",
                "config": {},
                "dependencies": [],
                "timeout_seconds": 300,
                "max_retries": 3,
            },
            {
                "node_id": "transform",
                "name": "Transform",
                "task_type": "data.transform",
                "config": {},
                "dependencies": ["extract"],
                "timeout_seconds": 300,
                "max_retries": 3,
            },
        ],
    )


def make_workflow(identifiers, status="draft"):
    return Workflow(
        id=identifiers["workflow_id"],
        organization_id=identifiers["organization_id"],
        name="Data Processing",
        description="Test workflow",
        status=status,
        created_by=identifiers["user_id"],
    )


def make_version(identifiers, definition, status="draft"):
    return WorkflowVersion(
        id=identifiers["version_id"],
        workflow_id=identifiers["workflow_id"],
        version_number=1,
        definition=definition.model_dump(mode="json"),
        status=status,
        created_by=identifiers["user_id"],
    )


@pytest.mark.asyncio
async def test_create_workflow_version(
    mock_db,
    mock_access,
    identifiers,
    valid_definition,
):
    workflow = make_workflow(identifiers)

    workflow_result = MagicMock()
    workflow_result.scalar_one_or_none.return_value = workflow

    version_number_result = MagicMock()
    version_number_result.scalar_one.return_value = None

    mock_db.execute.side_effect = [
        workflow_result,
        version_number_result,
    ]

    version = await workflow_version_service.create_workflow_version(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        workflow_id=identifiers["workflow_id"],
        user_id=identifiers["user_id"],
        definition=valid_definition,
    )

    assert isinstance(version, WorkflowVersion)
    assert version.version_number == 1
    assert version.workflow_id == identifiers["workflow_id"]

    mock_access.assert_awaited_once()
    assert mock_db.execute.await_count == 2
    mock_db.add.assert_called_once_with(version)
    mock_db.flush.assert_awaited_once()
    mock_db.refresh.assert_awaited_once_with(version)


@pytest.mark.asyncio
async def test_create_next_workflow_version(
    mock_db,
    mock_access,
    identifiers,
    valid_definition,
):
    workflow = make_workflow(identifiers)

    workflow_result = MagicMock()
    workflow_result.scalar_one_or_none.return_value = workflow

    version_number_result = MagicMock()
    version_number_result.scalar_one.return_value = 3

    mock_db.execute.side_effect = [
        workflow_result,
        version_number_result,
    ]

    version = await workflow_version_service.create_workflow_version(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        workflow_id=identifiers["workflow_id"],
        user_id=identifiers["user_id"],
        definition=valid_definition,
    )

    assert version.version_number == 4


@pytest.mark.asyncio
async def test_create_version_for_nonexistent_workflow(
    mock_db,
    mock_access,
    identifiers,
    valid_definition,
):
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = result

    with pytest.raises(ValueError, match="Workflow not found"):
        await workflow_version_service.create_workflow_version(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            workflow_id=identifiers["workflow_id"],
            user_id=identifiers["user_id"],
            definition=valid_definition,
        )

    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_create_version_with_invalid_dag(
    mock_db,
    mock_access,
    identifiers,
):
    workflow = make_workflow(identifiers)

    result = MagicMock()
    result.scalar_one_or_none.return_value = workflow
    mock_db.execute.return_value = result

    invalid_definition = WorkflowDefinition(
        name="Invalid Workflow",
        nodes=[
            {
                "node_id": "A",
                "name": "Node A",
                "task_type": "test.task",
                "config": {},
                "dependencies": ["MISSING"],
                "timeout_seconds": 300,
                "max_retries": 3,
            }
        ],
    )

    with pytest.raises(ValueError, match="Invalid workflow DAG"):
        await workflow_version_service.create_workflow_version(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            workflow_id=identifiers["workflow_id"],
            user_id=identifiers["user_id"],
            definition=invalid_definition,
        )

    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_get_workflow_version(
    mock_db,
    mock_access,
    identifiers,
    valid_definition,
):
    expected_version = make_version(
        identifiers,
        valid_definition,
    )

    result = MagicMock()
    result.scalar_one_or_none.return_value = expected_version
    mock_db.execute.return_value = result

    version = await workflow_version_service.get_workflow_version(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        workflow_id=identifiers["workflow_id"],
        version_id=identifiers["version_id"],
        user_id=identifiers["user_id"],
    )

    assert version is expected_version
    mock_access.assert_awaited_once()
    mock_db.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_nonexistent_workflow_version(
    mock_db,
    mock_access,
    identifiers,
):
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = result

    with pytest.raises(
        ValueError,
        match="Workflow version not found",
    ):
        await workflow_version_service.get_workflow_version(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            workflow_id=identifiers["workflow_id"],
            version_id=identifiers["version_id"],
            user_id=identifiers["user_id"],
        )


@pytest.mark.asyncio
async def test_list_workflow_versions(
    mock_db,
    mock_access,
    identifiers,
    valid_definition,
):
    workflow_result = MagicMock()
    workflow_result.scalar_one_or_none.return_value = (
        identifiers["workflow_id"]
    )

    versions = [
        make_version(identifiers, valid_definition),
    ]

    versions_result = MagicMock()
    versions_result.scalars.return_value.all.return_value = versions

    mock_db.execute.side_effect = [
        workflow_result,
        versions_result,
    ]

    result = await workflow_version_service.list_workflow_versions(
        db=mock_db,
        organization_id=identifiers["organization_id"],
        workflow_id=identifiers["workflow_id"],
        user_id=identifiers["user_id"],
        offset=0,
        limit=50,
    )

    assert result == versions
    assert mock_db.execute.await_count == 2


@pytest.mark.asyncio
async def test_publish_workflow_version(
    mock_db,
    mock_access,
    identifiers,
    valid_definition,
):
    workflow = make_workflow(identifiers)
    version = make_version(identifiers, valid_definition)

    workflow_result = MagicMock()
    workflow_result.scalar_one_or_none.return_value = workflow

    version_result = MagicMock()
    version_result.scalar_one_or_none.return_value = version

    mock_db.execute.side_effect = [
        workflow_result,
        version_result,
    ]

    published_version = (
        await workflow_version_service.publish_workflow_version(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            workflow_id=identifiers["workflow_id"],
            version_id=identifiers["version_id"],
            user_id=identifiers["user_id"],
        )
    )

    assert published_version.status == "published"
    assert published_version.published_at is not None
    assert workflow.status == "active"

    mock_db.flush.assert_awaited_once()
    mock_db.refresh.assert_awaited_once_with(version)


@pytest.mark.asyncio
async def test_cannot_publish_already_published_version(
    mock_db,
    mock_access,
    identifiers,
    valid_definition,
):
    workflow = make_workflow(identifiers)
    version = make_version(
        identifiers,
        valid_definition,
        status="published",
    )

    workflow_result = MagicMock()
    workflow_result.scalar_one_or_none.return_value = workflow

    version_result = MagicMock()
    version_result.scalar_one_or_none.return_value = version

    mock_db.execute.side_effect = [
        workflow_result,
        version_result,
    ]

    with pytest.raises(
        ValueError,
        match="Workflow version is already published",
    ):
        await workflow_version_service.publish_workflow_version(
            db=mock_db,
            organization_id=identifiers["organization_id"],
            workflow_id=identifiers["workflow_id"],
            version_id=identifiers["version_id"],
            user_id=identifiers["user_id"],
        )

    mock_db.flush.assert_not_awaited()
