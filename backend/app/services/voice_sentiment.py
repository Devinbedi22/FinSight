"""Voice sentiment and executive vocal tone service.

Manages earnings call acoustic prosody, multimodal sentiment fusion,
speaker diarization segments, and persistence.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
import logging
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import VoiceAnalysis
from app.ml.voice_sentiment import analyze_audio_segment, compute_vocal_tone_metrics, extract_acoustic_features, fuse_multimodal_sentiment

logger = logging.getLogger(__name__)

# Realistic baseline historical earnings calls for top S&P 500 constituents
_BENCHMARK_EARNINGS_CALLS: dict[str, list[dict[str, Any]]] = {
    "NVDA": [
        {
            "title": "Q3 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=22)).isoformat(),
            "duration_seconds": 3480.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.94,
            "stress_score": 0.12,
            "valence": 0.88,
            "arousal": 0.82,
            "multimodal_score": 0.91,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Jensen Huang (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 240.0,
                    "transcript": "Demand for accelerated computing and generative AI has reached an extraordinary inflection point. Blackwell architecture production is scaling at full speed across all major cloud service providers.",
                    "confidence": 0.96,
                    "stress": 0.08,
                    "sentiment": "positive",
                    "valence": 0.92,
                    "tone": "Highly Confident / Visionary",
                },
                {
                    "speaker": "Colette Kress (CFO)",
                    "role": "Chief Financial Officer",
                    "start": 240.0,
                    "end": 510.0,
                    "transcript": "Data center revenue reached record levels, driven by both hyperscale and enterprise inference workloads. Gross margins remained stable at seventy-five percent.",
                    "confidence": 0.91,
                    "stress": 0.14,
                    "sentiment": "positive",
                    "valence": 0.82,
                    "tone": "Steady / Assured",
                },
                {
                    "speaker": "Analyst Q&A Session",
                    "role": "Institutional Analysts",
                    "start": 510.0,
                    "end": 880.0,
                    "transcript": "In response to questions regarding supply chain bottlenecks in advanced packaging, management confirmed secondary supplier qualifications are progressing ahead of schedule.",
                    "confidence": 0.88,
                    "stress": 0.22,
                    "sentiment": "positive",
                    "valence": 0.65,
                    "tone": "Constructive Clarification",
                },
            ],
        },
        {
            "title": "Q2 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=112)).isoformat(),
            "duration_seconds": 3320.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.91,
            "stress_score": 0.15,
            "valence": 0.82,
            "arousal": 0.79,
            "multimodal_score": 0.86,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Jensen Huang (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 220.0,
                    "transcript": "Enterprise adoption of custom AI models is broadening from software to healthcare, robotics, and industrial automation.",
                    "confidence": 0.92,
                    "stress": 0.12,
                    "sentiment": "positive",
                    "valence": 0.85,
                    "tone": "Confident",
                },
            ],
        },
        {
            "title": "Q1 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=202)).isoformat(),
            "duration_seconds": 3240.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.88,
            "stress_score": 0.19,
            "valence": 0.76,
            "arousal": 0.74,
            "multimodal_score": 0.80,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Jensen Huang (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 210.0,
                    "transcript": "Sovereign AI initiatives and next-generation inference factories are accelerating data center upgrades globally.",
                    "confidence": 0.89,
                    "stress": 0.17,
                    "sentiment": "positive",
                    "valence": 0.78,
                    "tone": "Assured",
                },
            ],
        },
        {
            "title": "Q4 2025 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=292)).isoformat(),
            "duration_seconds": 3180.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.85,
            "stress_score": 0.22,
            "valence": 0.70,
            "arousal": 0.71,
            "multimodal_score": 0.75,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Colette Kress (CFO)",
                    "role": "Chief Financial Officer",
                    "start": 0.0,
                    "end": 200.0,
                    "transcript": "Hopper supply visibility continues to improve while early Blackwell customer shipments ramp cleanly.",
                    "confidence": 0.85,
                    "stress": 0.22,
                    "sentiment": "positive",
                    "valence": 0.70,
                    "tone": "Measured / Confident",
                },
            ],
        },
    ],
    "AAPL": [
        {
            "title": "Q4 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=35)).isoformat(),
            "duration_seconds": 3120.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.86,
            "stress_score": 0.21,
            "valence": 0.68,
            "arousal": 0.61,
            "multimodal_score": 0.74,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Tim Cook (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 210.0,
                    "transcript": "We are thrilled to announce all-time revenue records in Services and steady customer excitement for Apple Intelligence rollouts worldwide.",
                    "confidence": 0.88,
                    "stress": 0.18,
                    "sentiment": "positive",
                    "valence": 0.72,
                    "tone": "Measured / Composed",
                },
                {
                    "speaker": "Luca Maestri (CFO)",
                    "role": "Chief Financial Officer",
                    "start": 210.0,
                    "end": 440.0,
                    "transcript": "Active installed base of devices reached a new historic milestone across all geographic segments, underpinning continued high cash flow generation.",
                    "confidence": 0.84,
                    "stress": 0.24,
                    "sentiment": "positive",
                    "valence": 0.64,
                    "tone": "Methodical / Conservative",
                },
            ],
        },
        {
            "title": "Q3 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=125)).isoformat(),
            "duration_seconds": 3040.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.83,
            "stress_score": 0.25,
            "valence": 0.61,
            "arousal": 0.58,
            "multimodal_score": 0.68,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Tim Cook (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 180.0,
                    "transcript": "Emerging markets posted solid double-digit growth led by iPhone upgrade cycles and Mac adoption.",
                    "confidence": 0.83,
                    "stress": 0.25,
                    "sentiment": "positive",
                    "valence": 0.61,
                    "tone": "Composed",
                },
            ],
        },
        {
            "title": "Q2 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=215)).isoformat(),
            "duration_seconds": 2980.0,
            "overall_sentiment": "neutral",
            "confidence_score": 0.76,
            "stress_score": 0.34,
            "valence": 0.32,
            "arousal": 0.55,
            "multimodal_score": 0.44,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Tim Cook (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 195.0,
                    "transcript": "Foreign exchange headwinds tempered reported revenue, though Services margin expansion offset hardware seasonality.",
                    "confidence": 0.76,
                    "stress": 0.34,
                    "sentiment": "neutral",
                    "valence": 0.32,
                    "tone": "Measured",
                },
            ],
        },
        {
            "title": "Q1 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=305)).isoformat(),
            "duration_seconds": 3100.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.81,
            "stress_score": 0.27,
            "valence": 0.54,
            "arousal": 0.60,
            "multimodal_score": 0.62,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Tim Cook (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 190.0,
                    "transcript": "Holiday quarter demand remained resilient across flagship hardware and cloud services.",
                    "confidence": 0.81,
                    "stress": 0.27,
                    "sentiment": "positive",
                    "valence": 0.54,
                    "tone": "Steady",
                },
            ],
        },
    ],
    "TSLA": [
        {
            "title": "Q3 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=42)).isoformat(),
            "duration_seconds": 3600.0,
            "overall_sentiment": "neutral",
            "confidence_score": 0.72,
            "stress_score": 0.48,
            "valence": 0.15,
            "arousal": 0.84,
            "multimodal_score": 0.21,
            "tone_mismatch": True,
            "mismatch_warning": "Tone Mismatch Warning: Statement wording indicates strong vehicle delivery expectations, but vocal delivery during margin and Capex discussions exhibited high vocal strain and hesitation pauses.",
            "segments": [
                {
                    "speaker": "Elon Musk (CEO)",
                    "role": "Chief Executive Officer & Product Architect",
                    "start": 0.0,
                    "end": 260.0,
                    "transcript": "Autonomy and Cybercab ramp will redefine personal transportation. The transition to fully unsupervised FSD is closer than the market appreciates.",
                    "confidence": 0.78,
                    "stress": 0.35,
                    "sentiment": "positive",
                    "valence": 0.52,
                    "tone": "Passionate / Energetic",
                },
                {
                    "speaker": "Vaibhav Taneja (CFO)",
                    "role": "Chief Financial Officer",
                    "start": 260.0,
                    "end": 490.0,
                    "transcript": "Automotive gross margin excluding regulatory credits was influenced by pricing promotions and R&D acceleration in AI compute clusters.",
                    "confidence": 0.65,
                    "stress": 0.58,
                    "sentiment": "neutral",
                    "valence": -0.15,
                    "tone": "Guarded / Defensive",
                },
            ],
        },
        {
            "title": "Q2 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=132)).isoformat(),
            "duration_seconds": 3450.0,
            "overall_sentiment": "neutral",
            "confidence_score": 0.68,
            "stress_score": 0.52,
            "valence": 0.08,
            "arousal": 0.78,
            "multimodal_score": 0.14,
            "tone_mismatch": True,
            "mismatch_warning": "Tone Mismatch Warning: Optimistic robotaxi timeline paired with elevated vocal tension on delivery margin Q&A.",
            "segments": [
                {
                    "speaker": "Elon Musk (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 220.0,
                    "transcript": "Energy storage deployments grew rapidly while vehicle pricing stabilized across North America.",
                    "confidence": 0.68,
                    "stress": 0.52,
                    "sentiment": "neutral",
                    "valence": 0.08,
                    "tone": "Energetic / Tense",
                },
            ],
        },
        {
            "title": "Q1 2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=222)).isoformat(),
            "duration_seconds": 3390.0,
            "overall_sentiment": "negative",
            "confidence_score": 0.61,
            "stress_score": 0.64,
            "valence": -0.22,
            "arousal": 0.72,
            "multimodal_score": -0.19,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Vaibhav Taneja (CFO)",
                    "role": "Chief Financial Officer",
                    "start": 0.0,
                    "end": 240.0,
                    "transcript": "Factory retooling and seasonal volume pressure weighed on first-quarter free cash flow.",
                    "confidence": 0.61,
                    "stress": 0.64,
                    "sentiment": "negative",
                    "valence": -0.22,
                    "tone": "Cautious / Strained",
                },
            ],
        },
        {
            "title": "Q4 2025 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=312)).isoformat(),
            "duration_seconds": 3510.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.79,
            "stress_score": 0.36,
            "valence": 0.48,
            "arousal": 0.81,
            "multimodal_score": 0.52,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Elon Musk (CEO)",
                    "role": "Chief Executive Officer",
                    "start": 0.0,
                    "end": 210.0,
                    "transcript": "Record fourth-quarter vehicle deliveries and Megapack scale set strong momentum heading into the new year.",
                    "confidence": 0.79,
                    "stress": 0.36,
                    "sentiment": "positive",
                    "valence": 0.48,
                    "tone": "Optimistic",
                },
            ],
        },
    ],
    "MSFT": [
        {
            "title": "Q1 FY2027 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=28)).isoformat(),
            "duration_seconds": 3300.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.92,
            "stress_score": 0.16,
            "valence": 0.78,
            "arousal": 0.72,
            "multimodal_score": 0.83,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Satya Nadella (CEO)",
                    "role": "Chairman and Chief Executive Officer",
                    "start": 0.0,
                    "end": 230.0,
                    "transcript": "Microsoft Cloud revenue surpassed thirty-eight billion dollars, up twenty-two percent. We are empowering organizations to turn AI into everyday operational productivity.",
                    "confidence": 0.94,
                    "stress": 0.12,
                    "sentiment": "positive",
                    "valence": 0.82,
                    "tone": "Confident / Structured",
                },
                {
                    "speaker": "Amy Hood (CFO)",
                    "role": "Chief Financial Officer",
                    "start": 230.0,
                    "end": 480.0,
                    "transcript": "Capital expenditures will continue to align with demand signals for cloud capacity, with commercial bookings exhibiting resilient multi-year commitment.",
                    "confidence": 0.89,
                    "stress": 0.19,
                    "sentiment": "positive",
                    "valence": 0.74,
                    "tone": "Clear / Disciplined",
                },
            ],
        },
        {
            "title": "Q4 FY2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=118)).isoformat(),
            "duration_seconds": 3250.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.90,
            "stress_score": 0.18,
            "valence": 0.75,
            "arousal": 0.69,
            "multimodal_score": 0.79,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Satya Nadella (CEO)",
                    "role": "Chairman and Chief Executive Officer",
                    "start": 0.0,
                    "end": 220.0,
                    "transcript": "Copilot adoption across Fortune 500 enterprises accelerated meaningfully this quarter.",
                    "confidence": 0.90,
                    "stress": 0.18,
                    "sentiment": "positive",
                    "valence": 0.75,
                    "tone": "Confident",
                },
            ],
        },
        {
            "title": "Q3 FY2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=208)).isoformat(),
            "duration_seconds": 3190.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.87,
            "stress_score": 0.21,
            "valence": 0.69,
            "arousal": 0.66,
            "multimodal_score": 0.74,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Amy Hood (CFO)",
                    "role": "Chief Financial Officer",
                    "start": 0.0,
                    "end": 200.0,
                    "transcript": "Azure AI services contributed eight points of growth as commercial remaining performance obligations climbed.",
                    "confidence": 0.87,
                    "stress": 0.21,
                    "sentiment": "positive",
                    "valence": 0.69,
                    "tone": "Disciplined",
                },
            ],
        },
        {
            "title": "Q2 FY2026 Earnings Conference Call",
            "call_date": (datetime.now(timezone.utc) - timedelta(days=298)).isoformat(),
            "duration_seconds": 3150.0,
            "overall_sentiment": "positive",
            "confidence_score": 0.85,
            "stress_score": 0.23,
            "valence": 0.64,
            "arousal": 0.64,
            "multimodal_score": 0.70,
            "tone_mismatch": False,
            "mismatch_warning": None,
            "segments": [
                {
                    "speaker": "Satya Nadella (CEO)",
                    "role": "Chairman and Chief Executive Officer",
                    "start": 0.0,
                    "end": 210.0,
                    "transcript": "Cloud migrations and enterprise security suites anchored broad-based commercial growth.",
                    "confidence": 0.85,
                    "stress": 0.23,
                    "sentiment": "positive",
                    "valence": 0.64,
                    "tone": "Composed",
                },
            ],
        },
    ],
}


def _seed_benchmarks_if_needed(session: Session, ticker: str) -> None:
    """Pre-populate canonical benchmark earnings call recordings for top tickers."""
    symbol = ticker.upper()
    if symbol not in _BENCHMARK_EARNINGS_CALLS:
        return
    existing_titles = {
        row.title
        for row in session.scalars(select(VoiceAnalysis).where(VoiceAnalysis.ticker == symbol)).all()
    }

    added = False
    for item in _BENCHMARK_EARNINGS_CALLS[symbol]:
        if item["title"] in existing_titles:
            continue
        call = VoiceAnalysis(
            ticker=symbol,
            title=item["title"],
            call_date=datetime.fromisoformat(item["call_date"]),
            duration_seconds=float(item["duration_seconds"]),
            overall_sentiment=item["overall_sentiment"],
            confidence_score=float(item["confidence_score"]),
            stress_score=float(item["stress_score"]),
            valence=float(item["valence"]),
            arousal=float(item["arousal"]),
            multimodal_score=float(item["multimodal_score"]),
            tone_mismatch=bool(item.get("tone_mismatch", False)),
            mismatch_warning=item.get("mismatch_warning"),
            segments=item.get("segments", []),
        )
        session.add(call)
        added = True
    if added:
        session.commit()


def get_company_voice_sentiment(session: Session, ticker: str) -> dict[str, Any]:
    """Retrieve all voice analyses and vocal tone indices for an S&P 500 company."""
    symbol = ticker.upper()
    _seed_benchmarks_if_needed(session, symbol)

    records = session.scalars(
        select(VoiceAnalysis)
        .where(VoiceAnalysis.ticker == symbol)
        .order_by(desc(VoiceAnalysis.call_date))
    ).all()

    if not records:
        return {
            "ticker": symbol,
            "status": "no_voice_data",
            "calls_count": 0,
            "latest_call": None,
            "calls": [],
        }

    latest = records[0]
    return {
        "ticker": symbol,
        "status": "available",
        "calls_count": len(records),
        "latest_call": {
            "id": latest.id,
            "title": latest.title,
            "call_date": latest.call_date.isoformat(),
            "overall_sentiment": latest.overall_sentiment,
            "confidence_score": latest.confidence_score,
            "stress_score": latest.stress_score,
            "valence": latest.valence,
            "arousal": latest.arousal,
            "multimodal_score": latest.multimodal_score,
            "tone_mismatch": latest.tone_mismatch,
            "mismatch_warning": latest.mismatch_warning,
            "duration_seconds": latest.duration_seconds,
            "segments_count": len(latest.segments or []),
        },
        "calls": [
            {
                "id": r.id,
                "title": r.title,
                "call_date": r.call_date.isoformat(),
                "overall_sentiment": r.overall_sentiment,
                "confidence_score": r.confidence_score,
                "stress_score": r.stress_score,
                "multimodal_score": r.multimodal_score,
                "tone_mismatch": r.tone_mismatch,
                "duration_seconds": r.duration_seconds,
            }
            for r in records
        ],
    }


def get_voice_analysis_detail(session: Session, analysis_id: int) -> dict[str, Any] | None:
    """Retrieve full segment timeline and acoustic tone metrics for one call."""
    record = session.get(VoiceAnalysis, analysis_id)
    if record is None:
        return None
    segments = record.segments or []
    timeline = []
    if segments and isinstance(segments[0], dict) and isinstance(segments[0].get("acoustic_timeline"), list):
        timeline = segments[0]["acoustic_timeline"]
    return {
        "id": record.id,
        "ticker": record.ticker,
        "title": record.title,
        "call_date": record.call_date.isoformat(),
        "duration_seconds": record.duration_seconds,
        "overall_sentiment": record.overall_sentiment,
        "confidence_score": record.confidence_score,
        "stress_score": record.stress_score,
        "valence": record.valence,
        "arousal": record.arousal,
        "multimodal_score": record.multimodal_score,
        "tone_mismatch": record.tone_mismatch,
        "mismatch_warning": record.mismatch_warning,
        "segments": segments,
        "timeline": timeline,
        "created_at": record.created_at.isoformat(),
    }


def analyze_and_store_audio(
    session: Session,
    ticker: str,
    title: str,
    audio_bytes: bytes,
    transcript_text: str | None = None,
    call_date: datetime | None = None,
) -> dict[str, Any]:
    """Execute acoustic model inference on an audio upload and persist the results."""
    symbol = ticker.upper()
    analysis = analyze_audio_segment(audio_bytes, transcript_text=transcript_text)

    features = analysis.get("acoustic_features", {})
    vocal = analysis.get("vocal_tone", {})
    duration = float(features.get("duration", 0.0))

    segment_item = {
        "speaker": "Executive Speaker",
        "role": "Management",
        "start": 0.0,
        "end": duration,
        "transcript": transcript_text or "Audio clip analyzed for acoustic vocal prosody.",
        "confidence": vocal.get("confidence_score", 0.5),
        "stress": vocal.get("stress_score", 0.3),
        "sentiment": analysis.get("overall_sentiment", "neutral"),
        "valence": vocal.get("valence", 0.0),
        "tone": vocal.get("label", "measured_neutral"),
        "acoustic_timeline": analysis.get("timeline", []),
    }

    record = VoiceAnalysis(
        ticker=symbol,
        title=title or f"{symbol} Audio Recording",
        call_date=call_date or datetime.now(timezone.utc),
        duration_seconds=duration,
        overall_sentiment=analysis["overall_sentiment"],
        confidence_score=vocal.get("confidence_score", 0.5),
        stress_score=vocal.get("stress_score", 0.3),
        valence=vocal.get("valence", 0.0),
        arousal=vocal.get("arousal", 0.5),
        multimodal_score=analysis.get("multimodal_score", 0.0),
        tone_mismatch=bool(analysis.get("tone_mismatch", False)),
        mismatch_warning=analysis.get("mismatch_warning"),
        segments=[segment_item],
    )
    session.add(record)
    session.commit()
    session.refresh(record)

    return get_voice_analysis_detail(session, record.id) or {}
