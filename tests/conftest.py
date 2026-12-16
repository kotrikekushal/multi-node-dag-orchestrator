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
