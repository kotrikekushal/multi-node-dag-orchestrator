
from fastapi import FastAPI

from orchestrator.api.routes.auth import router as auth_router
from orchestrator.core.config import get_settings
from orchestrator.api.routes.organizations import router as organizations_router
from orchestrator.api.routes import organization_memberships
from orchestrator.api.routes import organization_invitations
from orchestrator.api.routes.workflows import router as workflows_router
from orchestrator.api.routes.workflow_versions import (
    router as workflow_versions_router,
)

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
)
app.include_router(auth_router)
app.include_router(organizations_router)
app.include_router(organization_memberships.router)
app.include_router(organization_invitations.router)
app.include_router(workflows_router)
app.include_router(workflow_versions_router)

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "application": settings.app_name,
    }