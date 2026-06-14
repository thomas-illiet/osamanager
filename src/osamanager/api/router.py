from fastapi import APIRouter

from osamanager.api.routers import applications, health, projects

router = APIRouter()
router.include_router(health.router)
router.include_router(applications.router)
router.include_router(projects.router)
