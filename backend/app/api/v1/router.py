from fastapi import APIRouter

from app.api.v1.routes import (
    applications,
    audit,
    auth,
    candidates,
    dashboard,
    jobs,
    matches,
    sources,
    users,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
api_router.include_router(candidates.router, prefix="/candidates", tags=["candidates"])
api_router.include_router(sources.router, prefix="/sources", tags=["sources"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["jobs"])
api_router.include_router(matches.router, prefix="/matches", tags=["matches"])
api_router.include_router(applications.router, prefix="/applications", tags=["applications"])
api_router.include_router(audit.router, prefix="/audit", tags=["audit"])
