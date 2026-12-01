"""Tests for decision-support signal gating and walk-forward backtesting."""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import NewsArticle, VoiceAnalysis
from app.main import app
from app.services.strategy import evaluate_decision_support_signal, run_walk_forward_backtest

client = TestClient(app)


def _synthetic_bars(count: int = 80, start_price: float = 100.0, daily_step: float = 0.5) -> list[dict]:
    start = date(2026, 1, 2)
    bars = []
    px = start_price
    for i in range(count):
        day = start + timedelta(days=i)
        # +1.4 / -0.8 alternation yields steady uptrend with RSI ~63 (< 75) and low vol
        px += (daily_step * 1.4) if i % 2 == 1 else -(daily_step * 0.8)
        bars.append({
            "date": day.isoformat(),
            "open": round(px - 0.1, 2),
            "high": round(px + 0.6, 2),
            "low": round(px - 0.6, 2),
            "close": round(px, 2),
            "volume": 1_000_000,
        })
    return bars


def test_decision_support_signal_applies_voice_veto() -> None:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(NewsArticle(
            title="Tesla reports record delivery volume",
            summary="Strong demand across global regions.",
            url="https://example.test/tsla-1",
            source="Reuters",
            published_at=datetime.now(timezone.utc) - timedelta(hours=5),
            sentiment="positive",
            sentiment_score=0.90,
            sentiment_scores={"positive": 0.90, "negative": 0.04, "neutral": 0.06},
            sentiment_status="processed",
            ticker_candidates=[{"ticker": "TSLA", "name": "Tesla", "entity_mentioned": True, "relevance_score": 0.9}],
            impact_predictions=[],
        ))
        session.add(VoiceAnalysis(
            ticker="TSLA",
            title="Q3 Earnings Call",
            call_date=datetime.now(timezone.utc) - timedelta(days=2),
            duration_seconds=1800.0,
            overall_sentiment="neutral",
            confidence_score=0.65,
            stress_score=0.72,
            valence=0.10,
            arousal=0.75,
            multimodal_score=0.18,
            tone_mismatch=True,
            mismatch_warning="Elevated stress during margin Q&A.",
            segments=[],
        ))
        session.commit()

        mock_context = {
            "regime": {"label": "uptrend", "criteria": "close > SMA50 > SMA200"},
            "indicators": {
                "rsi_14": {"value": 58.0},
                "sma_20": {"value": 240.0},
                "sma_50": {"value": 230.0},
            },
        }
        with patch("app.services.strategy.get_sp500_universe", return_value=[{"ticker": "TSLA", "name": "Tesla", "sector": "Consumer Discretionary"}]), \
             patch("app.services.strategy.get_company_market_context", return_value=mock_context), \
             patch("app.services.strategy.predict_expected_return", return_value={"expected_return": 0.04, "status": "ok"}):
            result = evaluate_decision_support_signal(session, "TSLA")

    engine.dispose()
    assert result["decision"] == "ABSTAIN"
    voice_gate = next(g for g in result["gates"] if g["gate"] == "Voice Prosody & Tone")
    assert voice_gate["status"] == "veto"


def test_walk_forward_backtest_computes_metrics_and_voice_veto() -> None:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    bars = _synthetic_bars(count=75, start_price=100.0, daily_step=0.6)
    spy_bars = _synthetic_bars(count=75, start_price=400.0, daily_step=0.4)

    with Session(engine) as session:
        # Place a stressed voice call around day 45 so strategy exits to cash on later sessions
        session.add(VoiceAnalysis(
            ticker="NVDA",
            title="Mid-Quarter Conference",
            call_date=datetime(2026, 2, 16, 16, 0, tzinfo=timezone.utc),
            duration_seconds=900.0,
            overall_sentiment="negative",
            confidence_score=0.45,
            stress_score=0.78,
            valence=-0.30,
            arousal=0.80,
            multimodal_score=-0.25,
            tone_mismatch=True,
            mismatch_warning="Stress spike.",
            segments=[],
        ))
        session.commit()

        with patch("app.services.strategy.get_sp500_universe", return_value=[{"ticker": "NVDA", "name": "NVIDIA", "sector": "Information Technology"}]), \
             patch("app.services.strategy.get_company_price_history", side_effect=lambda sym, period="1y": spy_bars if sym == "^GSPC" else bars):
            res_with_veto = run_walk_forward_backtest(session, "NVDA", period="1y", fee_bps=10.0, use_voice_veto=True)
            res_no_veto = run_walk_forward_backtest(session, "NVDA", period="1y", fee_bps=10.0, use_voice_veto=False)

    engine.dispose()
    assert res_with_veto["sessions_evaluated"] == len(bars) - 20 - 2
    assert res_with_veto["metrics"]["strategy"]["exposure"] < res_no_veto["metrics"]["strategy"]["exposure"]
    assert any("Voice prosody" in row["reason"] for row in res_with_veto["series"])
    assert "strategy_drawdown" in res_with_veto["series"][0]


def test_strategy_endpoints_validation() -> None:
    resp = client.get("/api/v1/strategy/backtest/NVDA?period=invalid")
    assert resp.status_code == 422


def test_portfolio_backtest_and_pdf_tear_sheet() -> None:
    from app.services.strategy import run_portfolio_backtest
    from app.services.tear_sheet import build_company_tear_sheet_pdf

    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    bars = _synthetic_bars(count=75, start_price=100.0, daily_step=0.6)
    spy_bars = _synthetic_bars(count=75, start_price=400.0, daily_step=0.4)

    with Session(engine) as session:
        with patch(
            "app.services.strategy.get_sp500_universe",
            return_value=[
                {"ticker": "NVDA", "name": "NVIDIA", "sector": "Information Technology"},
                {"ticker": "AAPL", "name": "Apple", "sector": "Information Technology"},
            ],
        ), patch(
            "app.services.strategy.get_company_price_history",
            side_effect=lambda sym, period="1y": spy_bars if sym == "^GSPC" else bars,
        ):
            port = run_portfolio_backtest(session, ["NVDA", "AAPL"], period="1y")

        mock_context = {
            "regime": {"label": "uptrend", "criteria": "close > SMA50 > SMA200"},
            "indicators": {
                "rsi_14": {"value": 58.0},
                "sma_20": {"value": 240.0},
                "sma_50": {"value": 230.0},
            },
        }
        with patch("app.services.strategy.get_sp500_universe", return_value=[{"ticker": "NVDA", "name": "NVIDIA", "sector": "Information Technology"}]), \
             patch("app.services.strategy.get_company_market_context", return_value=mock_context), \
             patch("app.services.tear_sheet.get_company_market_context", return_value=mock_context), \
             patch("app.services.tear_sheet.get_company_market_row", return_value={"ticker": "NVDA", "name": "NVIDIA", "sector": "Information Technology", "price": 150.0, "change_percent": 0.02}):
            pdf_bytes = build_company_tear_sheet_pdf(session, "NVDA")

    engine.dispose()
    assert port["tickers"] == ["NVDA", "AAPL"]
    assert len(port["constituents"]) == 2
    assert port["sessions_evaluated"] == len(bars) - 22
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000
