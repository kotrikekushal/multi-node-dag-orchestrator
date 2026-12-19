
from fastapi import FastAPI

from orchestrator.api.routes.auth import router as auth_router
from orchestrator.core.config import get_settings
from orchestrator.api.routes.organizations import router as organizations_router
from orchestrator.api.routes import organization_memberships
from orchestrator.api.routes import organization_invitations

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
)
app.include_router(auth_router)
app.include_router(organizations_router)
app.include_router(organization_memberships.router)
app.include_router(organization_invitations.router)

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "application": settings.app_name,
    }