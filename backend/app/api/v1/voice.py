"""Voice and earnings call acoustic sentiment API endpoints."""

from datetime import datetime
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.voice_sentiment import (
    analyze_and_store_audio,
    get_company_voice_sentiment,
    get_voice_analysis_detail,
)

router = APIRouter()
logger = logging.getLogger(__name__)


class SyntheticVoiceRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=16)
    title: str = Field(min_length=3, max_length=255)
    transcript: str = Field(min_length=3, max_length=5000)
    simulated_tone: str = Field(default="confident", pattern="^(confident|cautious|stressed|neutral)$")


@router.get("/voice/companies/{ticker}")
def company_voice_sentiment(ticker: str, session: Session = Depends(get_db)) -> dict:
    """Retrieve historical earnings call voice sentiment and acoustic prosody for a company."""
    try:
        return get_company_voice_sentiment(session, ticker)
    except Exception as exc:
        logger.exception("Error fetching voice sentiment ticker=%s", ticker)
        raise HTTPException(status_code=502, detail=f"Voice sentiment unavailable: {exc}") from exc


@router.get("/voice/{analysis_id}")
def voice_analysis_detail(analysis_id: int, session: Session = Depends(get_db)) -> dict:
    """Retrieve full segment timeline and speaker tone breakdown for an earnings call."""
    detail = get_voice_analysis_detail(session, analysis_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Voice analysis record not found")
    return detail


@router.post("/voice/upload")
async def upload_audio_for_analysis(
    ticker: Annotated[str, Form(min_length=1, max_length=16)],
    title: Annotated[str, Form(min_length=3, max_length=255)],
    file: Annotated[UploadFile, File(...)],
    transcript: Annotated[str | None, Form()] = None,
    session: Session = Depends(get_db),
) -> dict:
    """Upload an audio clip (WAV/audio) for acoustic feature extraction and multimodal sentiment scoring."""
    try:
        content = await file.read()
        if len(content) == 0:
            raise HTTPException(status_code=422, detail="Uploaded audio file is empty.")
        if len(content) > 25 * 1024 * 1024:
            raise HTTPException(status_code=422, detail="Audio file exceeds maximum size limit (25 MB).")

        result = analyze_and_store_audio(
            session=session,
            ticker=ticker,
            title=title,
            audio_bytes=content,
            transcript_text=transcript,
        )
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Audio voice analysis failed ticker=%s", ticker)
        raise HTTPException(status_code=500, detail=f"Voice sentiment analysis failed: {exc}") from exc
