import asyncio
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from orchestrator.core.config import get_settings
from orchestrator.core.database import get_db_session
from orchestrator.db import models  # noqa: F401
from orchestrator.db.base import Base
from orchestrator.main import app
from uuid import uuid4
from datetime import datetime, timezone
from orchestrator.db.models.organization import Organization
from orchestrator.db.models.organization_membership import OrganizationMembership
from orchestrator.db.models.user import User
from orchestrator.db.models.workflow import Workflow
from orchestrator.db.models.workflow_execution import WorkflowExecution
from orchestrator.db.models.workflow_version import WorkflowVersion
from orchestrator.services.execution_service import create_workflow_execution

def pytest_configure():
    # Psycopg async requires a SelectorEventLoop on Windows.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(
            asyncio.WindowsSelectorEventLoopPolicy()
        )

settings = get_settings()

if settings.test_database_url is None:
    raise RuntimeError(
        "TEST_DATABASE_URL must be configured to run authentication tests"
    )

test_database_url = settings.test_database_url.get_secret_value()

# Never allow test cleanup to target the development database.
if make_url(test_database_url).database != "orchestrator_test":
    raise RuntimeError(
        "Tests can only run against the orchestrator_test database"
    )

test_engine = create_async_engine(
    test_database_url,
    echo=False,
    poolclass=NullPool,
)

TestSessionFactory = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def override_get_db_session():
    async with TestSessionFactory() as session:
        yield session

async def create_test_tables():
    async with test_engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def drop_test_tables():
    async with test_engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)


@pytest.fixture
def client():
    asyncio.run(drop_test_tables())
    asyncio.run(create_test_tables())

    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        asyncio.run(drop_test_tables())


@pytest.fixture(scope="session", autouse=True)
def close_test_engine():
    yield
    asyncio.run(test_engine.dispose())

@pytest.fixture
def execution_context(client):
    async def create_context():
        async with TestSessionFactory() as db:
            # 1. Create user
            user = User(
                email="service-test@example.com",
                password_hash="test-password-hash",
                is_active=True,
            )
            db.add(user)
            await db.flush()

            # 2. Create organization
            organization = Organization(
                name="Service Test Organization",
                slug=f"service-test-{uuid4().hex[:8]}",
            )
            db.add(organization)
            await db.flush()

            # 3. Add user as organization admin
            membership = OrganizationMembership(
                organization_id=organization.id,
                user_id=user.id,
                role="admin",
                status="active",
            )
            db.add(membership)
            await db.flush()

            # 4. Create workflow
            workflow = Workflow(
                id=uuid4(),
                organization_id=organization.id,
                name="Service Test Workflow",
                description="Workflow for service tests",
                status="active",
                created_by=user.id,
            )
            db.add(workflow)
            await db.flush()

            # 5. Create published workflow version
            version = WorkflowVersion(
                id=uuid4(),
                workflow_id=workflow.id,
                version_number=1,
                definition={
                    "name": "Service Test Workflow",
                    "nodes": [
                        {
                            "node_id": "node_a",
                            "name": "Node A",
                            "task_type": "test",
                            "config": {},
                            "dependencies": [],
                            "timeout_seconds": 300,
                            "max_retries": 3,
                        },
                        {
                            "node_id": "node_b",
                            "name": "Node B",
                            "task_type": "test",
                            "config": {},
                            "dependencies": ["node_a"],
                            "timeout_seconds": 300,
                            "max_retries": 3,
                        },
                    ],
                },
                status="published",
                created_by=user.id,
                published_at=datetime.now(timezone.utc),
            )
            db.add(version)
            await db.flush()

            # 6. Create workflow execution
            execution = await create_workflow_execution(
                db,
                organization_id=organization.id,
                workflow_id=workflow.id,
                workflow_version_id=version.id,
                triggered_by_user_id=user.id,
            )

            await db.commit()

            return {
                "user_id": user.id,
                "organization_id": organization.id,
                "workflow_id": workflow.id,
                "workflow_version_id": version.id,
                "execution_id": execution.id,
            }

    return asyncio.run(create_context())
