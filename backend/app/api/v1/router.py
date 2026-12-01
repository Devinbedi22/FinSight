"""Version 1 API router."""

from fastapi import APIRouter
from app.api.v1.comparison import router as comparison_router
from app.api.v1.news import router as news_router
from app.api.v1.research import router as research_router
from app.api.v1.strategy import router as strategy_router
from app.api.v1.voice import router as voice_router

router = APIRouter()
router.include_router(comparison_router, tags=["comparison"])
router.include_router(news_router, tags=["news"])
router.include_router(research_router, tags=["research"])
router.include_router(strategy_router, tags=["strategy"])
router.include_router(voice_router, tags=["voice"])
