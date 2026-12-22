from fastapi import APIRouter

from sitara.api.files import router as files_router
from sitara.api.goals import router as goals_router
from sitara.api.scheduler_skills import router as scheduler_skills_router
from sitara.api.settings import router as settings_router
from sitara.api.vision import router as vision_router
from sitara.api.voice import router as voice_router
from sitara.api.ws import router as ws_router
from sitara.api.live import router as live_router

api_router = APIRouter()
api_router.include_router(files_router)
api_router.include_router(goals_router)
api_router.include_router(vision_router)
api_router.include_router(voice_router)
api_router.include_router(settings_router)
api_router.include_router(scheduler_skills_router)
api_router.include_router(ws_router)
api_router.include_router(live_router)
