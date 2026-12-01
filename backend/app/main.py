"""FastAPI application entry point."""

import os
os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("USE_TORCH", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.api.health import router as health_router
from app.api.v1.router import router as v1_router
from app.core.config import get_settings
from app.db.session import get_engine
from app.db.models import NewsArticle
from app.services.news import backfill_canonical_news_urls, backfill_missing_impacts, bootstrap_news_archive, ingest_latest, refresh_stored_usefulness
from app.services.sentiment import process_pending_sentiment

settings = get_settings()
scheduler = BackgroundScheduler(daemon=True)
logger = logging.getLogger(__name__)


def _scheduled_ingest() -> None:
    limit = max(1, min(settings.news_ingest_limit, 100))
    logger.info("Scheduled news ingestion starting (limit=%d)", limit)
    try:
        with Session(get_engine()) as session:
            archive_result = None
            stored_count = session.query(NewsArticle.id).count()
            if stored_count < settings.news_archive_bootstrap_articles:
                logger.info(
                    "News archive below target: stored=%d target=%d; resuming archive bootstrap",
                    stored_count, settings.news_archive_bootstrap_articles,
                )
                archive_result = bootstrap_news_archive(session)
            relevance_backfilled = refresh_stored_usefulness(session, limit=25)
            backfilled = backfill_missing_impacts(session, limit=50)
            canonicalized = backfill_canonical_news_urls(session, limit=250)
            result = ingest_latest(session, limit=limit)
            sentiment_queued = process_pending_sentiment(session, limit=20)
        logger.info(
            "Scheduled news ingestion complete: archive=%s fetched=%d created=%d skipped=%d backfilled_relevance=%d backfilled_impacts=%d canonicalized=%d sentiment_queued=%d",
            archive_result, result["fetched"], result["created"], result["skipped"], relevance_backfilled, backfilled, canonicalized, sentiment_queued,
        )
    except Exception:
        logger.exception("Scheduled news ingestion failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        with Session(get_engine()) as session:
            from app.services.news_seed import seed_news_if_empty
            seed_news_if_empty(session)
    except Exception as exc:
        logger.warning("Could not check/seed initial news on startup: %s", exc)

    if settings.news_ingest_enabled:
        logger.info(
            "Automatic news ingestion enabled: every %d minutes; first run in 30 seconds",
            max(1, settings.news_poll_minutes),
        )
        scheduler.add_job(
            _scheduled_ingest,
            "interval",
            minutes=max(1, settings.news_poll_minutes),
            next_run_time=datetime.now(timezone.utc) + timedelta(seconds=30),
            id="financial-news-ingest",
            replace_existing=True,
            max_instances=1,
        )
        scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)

app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Has-More", "X-Next-Cursor"],
)
app.include_router(health_router)
app.include_router(v1_router, prefix="/api/v1")
