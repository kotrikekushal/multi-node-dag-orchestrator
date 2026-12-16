
from fastapi import FastAPI

from orchestrator.api.routes.auth import router as auth_router
from orchestrator.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
)

app.include_router(auth_router)

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "application": settings.app_name,
    }