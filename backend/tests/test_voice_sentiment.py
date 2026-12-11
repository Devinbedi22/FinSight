"""Tests for the voice sentiment analysis model and API endpoints."""

import io
import wave
import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.ml.voice_sentiment import (
    analyze_audio_segment,
    compute_vocal_tone_metrics,
    extract_acoustic_features,
    fuse_multimodal_sentiment,
)

client = TestClient(app)


def _generate_synthetic_wav(duration_seconds: float = 1.0, freq: float = 220.0, sample_rate: int = 16000) -> bytes:
    """Generate a valid PCM 16-bit mono WAV in-memory."""
    t = np.linspace(0, duration_seconds, int(sample_rate * duration_seconds), endpoint=False)
    # Add a sine wave with some amplitude modulation to simulate speech
    waveform = (0.5 * np.sin(2 * np.pi * freq * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 3.0 * t)))
    pcm_data = (waveform * 32767).astype(np.int16).tobytes()

    bio = io.BytesIO()
    with wave.open(bio, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_data)
    return bio.getvalue()


def test_extract_acoustic_features() -> None:
    wav_bytes = _generate_synthetic_wav(duration_seconds=1.5, freq=180.0)
    res = analyze_audio_segment(wav_bytes, transcript_text="We achieved record quarterly performance.")

    assert "acoustic_features" in res
    assert "vocal_tone" in res
    assert res["overall_sentiment"] in {"positive", "neutral", "negative"}
    assert 0.0 <= res["vocal_tone"]["confidence_score"] <= 1.0
    assert 0.0 <= res["vocal_tone"]["stress_score"] <= 1.0


def test_multimodal_fusion_detects_tone_mismatch() -> None:
    # Optimistic wording
    text_sentiment = {
        "label": "positive",
        "score": 0.95,
        "scores": {"positive": 0.95, "negative": 0.02, "neutral": 0.03},
    }
    # Highly stressed, defensive vocal tone
    stressed_vocal = {
        "confidence_score": 0.25,
        "stress_score": 0.85,
        "valence": -0.45,
        "arousal": 0.70,
        "tone_label": "cautious_stressed",
    }

    fusion = fuse_multimodal_sentiment(stressed_vocal, text_sentiment=text_sentiment)
    assert fusion["tone_mismatch"] is True
    assert fusion["mismatch_type"] == "hedging_or_defensive_tone"
    assert "Tone Mismatch Warning" in fusion["mismatch_warning"]


def test_get_company_voice_sentiment() -> None:
    response = client.get("/api/v1/voice/companies/NVDA")
    assert response.status_code == 200
    data = response.json()

    assert data["ticker"] == "NVDA"
    assert data["status"] == "available"
    assert data["calls_count"] >= 1
    assert data["latest_call"]["confidence_score"] > 0.80

    call_id = data["latest_call"]["id"]
    detail_resp = client.get(f"/api/v1/voice/{call_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["ticker"] == "NVDA"
    assert len(detail["segments"]) > 0
    assert detail["segments"][0]["speaker"].startswith("Jensen")


def test_upload_audio_endpoint() -> None:
    wav_bytes = _generate_synthetic_wav(duration_seconds=1.0, freq=150.0)

    files = {"file": ("test_call.wav", wav_bytes, "audio/wav")}
    data = {
        "ticker": "AAPL",
        "title": "Tim Cook Keynote Voice Clip",
        "transcript": "Good morning. Today we are sharing our breakthrough innovations.",
    }

    response = client.post("/api/v1/voice/upload", data=data, files=files)
    assert response.status_code == 200
    payload = response.json()

    assert payload["ticker"] == "AAPL"
    assert payload["title"] == "Tim Cook Keynote Voice Clip"
    assert len(payload["segments"]) == 1
    assert payload["confidence_score"] > 0.0
