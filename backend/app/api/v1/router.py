"""Version 1 API router aggregator."""

from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.care_tasks import router as care_tasks_router
from app.api.v1.community import router as community_router
from app.api.v1.contact import router as contact_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.growth_journal import router as growth_journal_router
from app.api.v1.health import router as health_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.plant_doctor import router as plant_doctor_router
from app.api.v1.plant_library import router as plant_library_router
from app.api.v1.plants import router as plants_router
from app.api.v1.rescue import router as rescue_router
from app.api.v1.users import router as users_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(plants_router)
api_router.include_router(care_tasks_router)
api_router.include_router(notifications_router)
api_router.include_router(plant_doctor_router)
api_router.include_router(rescue_router)
api_router.include_router(plant_library_router)
api_router.include_router(growth_journal_router)
api_router.include_router(community_router)
api_router.include_router(contact_router)
api_router.include_router(dashboard_router)
