"""Decision-support signal gating and point-in-time walk-forward backtester.

Combines FinSight's decision-support layers (technical regime, FinBERT news
polarity, FinancialBERT return forecast, and Voice Sentiment prosody vetoes)
into an auditable TRADE / WATCH / ABSTAIN gate and a walk-forward backtest
with realistic next-session open execution and transaction costs.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import logging
from math import sqrt
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import NewsArticle, VoiceAnalysis
from app.ml.financialbert import predict_expected_return
from app.services.market import get_company_price_history
from app.services.market_context import (
    BENCHMARK_TICKER,
    TRADING_DAYS,
    _mean,
    _returns,
    _rsi,
    _sample_std,
    get_company_market_context,
)
from app.services.news import rerank_company_news, review_stored_article
from app.services.universe import get_sp500_universe

logger = logging.getLogger(__name__)

BACKTEST_PERIODS = {"6mo", "1y", "5y"}


def _max_drawdown(equity_curve: list[float]) -> tuple[float, list[float]]:
    """Compute maximum drawdown and daily drawdown series from normalized equity."""
    peak = 0.0
    max_dd = 0.0
    drawdowns: list[float] = []
    for eq in equity_curve:
        if eq > peak:
            peak = eq
        dd = (eq / peak - 1.0) if peak > 0 else 0.0
        drawdowns.append(round(dd, 6))
        if dd < max_dd:
            max_dd = dd
    return round(max_dd, 6), drawdowns


def _performance_summary(daily_returns: list[float], equity_curve: list[float]) -> dict[str, Any]:
    """Compute return, CAGR, annualized volatility, Sharpe ratio, and max drawdown."""
    n = len(daily_returns)
    if n == 0 or not equity_curve:
        return {
            "total_return": 0.0,
            "cagr": 0.0,
            "annualized_volatility": 0.0,
            "sharpe_ratio": 0.0,
            "max_drawdown": 0.0,
        }
    final_eq = equity_curve[-1]
    total_return = final_eq - 1.0
    years = max(1.0 / TRADING_DAYS, n / float(TRADING_DAYS))
    cagr = (final_eq ** (1.0 / years) - 1.0) if final_eq > 0 else -1.0
    vol_daily = _sample_std(daily_returns) or 0.0
    ann_vol = vol_daily * sqrt(TRADING_DAYS)
    mean_daily = sum(daily_returns) / n
    sharpe = (mean_daily / vol_daily) * sqrt(TRADING_DAYS) if vol_daily > 1e-12 else 0.0
    max_dd, _ = _max_drawdown(equity_curve)
    return {
        "total_return": round(total_return, 6),
        "cagr": round(cagr, 6),
        "annualized_volatility": round(ann_vol, 6),
        "sharpe_ratio": round(sharpe, 3),
        "max_drawdown": max_dd,
    }


def _load_company_news_signals(session: Session, ticker: str) -> list[dict[str, Any]]:
    """Load persisted company-linked news articles with FinBERT sentiment."""
    symbol = ticker.upper()
    rows = session.scalars(
        select(NewsArticle)
        .where(NewsArticle.published_at.is_not(None))
        .order_by(desc(NewsArticle.published_at))
        .limit(500)
    ).all()
    matched: list[dict[str, Any]] = []
    for article in rows:
        reviewed = review_stored_article(article, refresh_usefulness=False)
        cand = next(
            (c for c in (reviewed.ticker_candidates or []) if str(c.get("ticker", "")).upper() == symbol),
            None,
        )
        if cand is None:
            continue
        scores = reviewed.sentiment_scores or {}
        pos = float(scores.get("positive", 0.0)) if scores else (1.0 if reviewed.sentiment == "positive" else 0.0)
        neg = float(scores.get("negative", 0.0)) if scores else (1.0 if reviewed.sentiment == "negative" else 0.0)
        polarity = pos - neg if reviewed.sentiment_status == "processed" else None
        matched.append({
            "id": reviewed.id,
            "title": reviewed.title,
            "description": reviewed.summary or reviewed.title,
            "published_at": reviewed.published_at,
            "published_date": reviewed.published_at.date().isoformat() if reviewed.published_at else None,
            "sentiment": reviewed.sentiment,
            "polarity": polarity,
            "relevance_score": cand.get("relevance_score"),
            "explicit_company_mention": bool(cand.get("entity_mentioned")),
        })
    return matched


def _load_voice_signals(session: Session, ticker: str) -> list[dict[str, Any]]:
    """Load persisted VoiceAnalysis records for a ticker."""
    symbol = ticker.upper()
    rows = session.scalars(
        select(VoiceAnalysis)
        .where(VoiceAnalysis.ticker == symbol)
        .order_by(desc(VoiceAnalysis.call_date))
    ).all()
    return [
        {
            "id": row.id,
            "title": row.title,
            "call_date": row.call_date.date().isoformat(),
            "overall_sentiment": row.overall_sentiment,
            "confidence_score": row.confidence_score,
            "stress_score": row.stress_score,
            "multimodal_score": row.multimodal_score,
            "tone_mismatch": row.tone_mismatch,
            "mismatch_warning": row.mismatch_warning,
        }
        for row in rows
    ]


def evaluate_decision_support_signal(session: Session, ticker: str) -> dict[str, Any]:
    """Evaluate all FinSight decision-support layers into a TRADE / WATCH / ABSTAIN gate."""
    symbol = ticker.upper()
    company = next((row for row in get_sp500_universe() if row["ticker"].upper() == symbol), None)
    if company is None:
        raise ValueError(f"Unsupported S&P 500 ticker: {symbol}")

    gates: list[dict[str, Any]] = []
    score = 50.0  # Neutral starting conviction
    vetoed = False

    # 1. Technical Regime & Momentum Gate
    try:
        context = get_company_market_context(symbol)
        regime_label = context["regime"]["label"]
        rsi_val = context["indicators"]["rsi_14"]["value"]
        sma_20 = context["indicators"]["sma_20"]["value"]
        sma_50 = context["indicators"]["sma_50"]["value"]
        if regime_label == "high_volatility":
            gates.append({
                "gate": "Technical Regime",
                "status": "veto",
                "detail": "Elevated volatility regime (>=35% annualized); risk-off bias.",
            })
            score -= 25
            vetoed = True
        elif regime_label == "downtrend":
            gates.append({
                "gate": "Technical Regime",
                "status": "warn",
                "detail": "Downtrend regime (close < SMA 50 < SMA 200).",
            })
            score -= 15
        elif regime_label == "uptrend" and (rsi_val is None or rsi_val < 75):
            gates.append({
                "gate": "Technical Regime",
                "status": "pass",
                "detail": f"Uptrend active with RSI-14 at {rsi_val:.1f}." if rsi_val else "Uptrend active.",
            })
            score += 18
        else:
            detail = f"Regime: {regime_label.replace('_', ' ')}"
            if sma_20 and sma_50 and sma_20 > sma_50:
                score += 8
                detail += " (SMA 20 > SMA 50)"
            gates.append({"gate": "Technical Regime", "status": "neutral", "detail": detail})
    except Exception as exc:
        gates.append({"gate": "Technical Regime", "status": "unavailable", "detail": str(exc)})

    # 2. News Sentiment & Relevance Gate
    news_items = _load_company_news_signals(session, symbol)
    scored_news = [item for item in news_items if item["polarity"] is not None]
    if scored_news:
        avg_polarity = sum(item["polarity"] for item in scored_news[:10]) / len(scored_news[:10])
        if avg_polarity >= 0.20:
            gates.append({
                "gate": "FinBERT News Polarity",
                "status": "pass",
                "detail": f"Positive net polarity (+{avg_polarity:.2f} across {len(scored_news[:10])} stories).",
            })
            score += 15
        elif avg_polarity <= -0.20:
            gates.append({
                "gate": "FinBERT News Polarity",
                "status": "warn",
                "detail": f"Negative net polarity ({avg_polarity:.2f} across {len(scored_news[:10])} stories).",
            })
            score -= 18
        else:
            gates.append({
                "gate": "FinBERT News Polarity",
                "status": "neutral",
                "detail": f"Balanced news sentiment ({avg_polarity:+.2f}).",
            })
    else:
        gates.append({
            "gate": "FinBERT News Polarity",
            "status": "unavailable",
            "detail": "No processed company-linked news sentiment available.",
        })

    # 3. FinancialBERT 30-Day Return Forecast Gate
    if news_items:
        top_k = max(1, min(get_settings().financialbert_news_top_k, 10))
        reranked = rerank_company_news(company["name"], news_items, top_k)
        combined_text = ". ".join(item["description"] for item in reranked)
        forecast = predict_expected_return(combined_text)
        expected_ret = forecast.get("expected_return")
        band = get_settings().impact_neutral_band
        if expected_ret is not None:
            if expected_ret > band:
                gates.append({
                    "gate": "FinancialBERT 30d Forecast",
                    "status": "pass",
                    "detail": f"Experimental 30d return estimate: +{expected_ret * 100:.2f}%.",
                })
                score += 12
            elif expected_ret < -band:
                gates.append({
                    "gate": "FinancialBERT 30d Forecast",
                    "status": "warn",
                    "detail": f"Experimental 30d return estimate: {expected_ret * 100:.2f}%.",
                })
                score -= 12
            else:
                gates.append({
                    "gate": "FinancialBERT 30d Forecast",
                    "status": "neutral",
                    "detail": f"Near-neutral 30d return estimate ({expected_ret * 100:+.2f}%).",
                })
        else:
            gates.append({
                "gate": "FinancialBERT 30d Forecast",
                "status": "unavailable",
                "detail": forecast.get("status", "checkpoint_missing"),
            })
    else:
        gates.append({
            "gate": "FinancialBERT 30d Forecast",
            "status": "unavailable",
            "detail": "Requires company news context.",
        })

    # 4. Voice Sentiment & Tone-Mismatch Veto Gate
    voice_calls = _load_voice_signals(session, symbol)
    if voice_calls:
        latest_call = voice_calls[0]
        if latest_call["tone_mismatch"] or latest_call["stress_score"] >= 0.60:
            gates.append({
                "gate": "Voice Prosody & Tone",
                "status": "veto",
                "detail": (
                    f"Tone divergence or elevated stress ({latest_call['stress_score'] * 100:.0f}%) "
                    f"detected in {latest_call['title']}."
                ),
            })
            score -= 22
            vetoed = True
        elif latest_call["confidence_score"] >= 0.75 and latest_call["overall_sentiment"] == "positive":
            gates.append({
                "gate": "Voice Prosody & Tone",
                "status": "pass",
                "detail": (
                    f"High executive confidence ({latest_call['confidence_score'] * 100:.0f}%) "
                    f"with low stress ({latest_call['stress_score'] * 100:.0f}%)."
                ),
            })
            score += 12
        else:
            gates.append({
                "gate": "Voice Prosody & Tone",
                "status": "neutral",
                "detail": f"Measured delivery ({latest_call['confidence_score'] * 100:.0f}% confidence).",
            })
    else:
        gates.append({
            "gate": "Voice Prosody & Tone",
            "status": "unavailable",
            "detail": "No earnings call audio indexed for this ticker.",
        })

    conviction = max(0, min(100, round(score)))
    if vetoed or conviction < 45:
        decision = "ABSTAIN"
    elif conviction >= 68:
        decision = "TRADE"
    else:
        decision = "WATCH"

    return {
        "ticker": symbol,
        "company": company["name"],
        "sector": company["sector"],
        "decision": decision,
        "conviction_score": conviction,
        "gates": gates,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": (
            "Research decision-support output only. Combines descriptive technicals, experimental news models, "
            "and voice prosody; not an automated trade order or investment advice."
        ),
    }


def run_walk_forward_backtest(
    session: Session,
    ticker: str,
    *,
    period: str = "1y",
    fee_bps: float = 10.0,
    use_news_gate: bool = True,
    use_voice_veto: bool = True,
) -> dict[str, Any]:
    """Simulate a bias-free walk-forward decision-support strategy against buy-and-hold and SPY.

    Signal evaluated after close[t] governs exposure during the next-open-to-next-open
    holding window [open[t+1] -> open[t+2]], preventing close-of-day look-ahead bias.
    """
    if period not in BACKTEST_PERIODS:
        raise ValueError(f"Unsupported backtest period: {period}")
    symbol = ticker.upper()
    company = next((row for row in get_sp500_universe() if row["ticker"].upper() == symbol), None)
    if company is None:
        raise ValueError(f"Unsupported S&P 500 ticker: {symbol}")

    bars = get_company_price_history(symbol, period=period)
    if len(bars) < 30:
        raise ValueError(f"Insufficient price history for {symbol} ({len(bars)} sessions).")

    spy_bars = get_company_price_history(BENCHMARK_TICKER, period=period)
    spy_by_date = {bar["date"]: bar for bar in spy_bars}

    news_signals = _load_company_news_signals(session, symbol) if use_news_gate else []
    voice_signals = _load_voice_signals(session, symbol) if use_voice_veto else []

    closes = [bar["close"] for bar in bars]
    fee_rate = max(0.0, fee_bps) / 10_000.0
    warmup = 20

    strategy_eq = 1.0
    bh_eq = 1.0
    spy_eq = 1.0
    prev_pos = 0

    strat_returns: list[float] = []
    bh_returns: list[float] = []
    spy_returns: list[float] = []
    strat_curve: list[float] = []
    bh_curve: list[float] = []
    spy_curve: list[float] = []
    series: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []

    invested_days = 0
    winning_days = 0
    trade_count = 0

    # Stop at len(bars) - 2 so open[t+1] and open[t+2] are both observed.
    for t in range(warmup, len(bars) - 2):
        bar_t = bars[t]
        bar_entry = bars[t + 1]
        bar_exit = bars[t + 2]
        decision_date = bar_t["date"]
        exec_date = bar_entry["date"]

        window_closes = closes[: t + 1]
        sma20 = _mean(window_closes, 20)
        sma50 = _mean(window_closes, 50)
        rsi14 = _rsi(window_closes, 14)
        rets20 = _returns(window_closes, 20)
        vol20 = (_sample_std(rets20) * sqrt(TRADING_DAYS)) if len(rets20) >= 2 else None

        # Point-in-time news filter (articles published on or before decision_date)
        news_veto = False
        if use_news_gate and news_signals:
            cutoff_start = (date.fromisoformat(decision_date) - timedelta(days=7)).isoformat()
            recent = [
                n["polarity"] for n in news_signals
                if n["published_date"] and cutoff_start <= n["published_date"] <= decision_date and n["polarity"] is not None
            ]
            if recent and (sum(recent) / len(recent)) < -0.30:
                news_veto = True

        # Point-in-time voice prosody veto (calls dated within trailing 90 days on or before decision_date)
        voice_veto = False
        if use_voice_veto and voice_signals:
            voice_start = (date.fromisoformat(decision_date) - timedelta(days=90)).isoformat()
            active_calls = [
                v for v in voice_signals
                if voice_start <= v["call_date"] <= decision_date
            ]
            if active_calls and (active_calls[0]["tone_mismatch"] or active_calls[0]["stress_score"] >= 0.60):
                voice_veto = True

        trend_ok = sma20 is not None and bar_t["close"] > sma20 and (sma50 is None or sma20 >= sma50 * 0.99)
        rsi_ok = rsi14 is None or rsi14 < 75.0
        vol_ok = vol20 is None or vol20 < 0.45

        if voice_veto:
            target_pos = 0
            reason = "ABSTAIN: Voice prosody stress/mismatch veto"
        elif news_veto:
            target_pos = 0
            reason = "ABSTAIN: Negative FinBERT news polarity"
        elif not vol_ok:
            target_pos = 0
            reason = "ABSTAIN: High volatility regime (>=45%)"
        elif not rsi_ok:
            target_pos = 0
            reason = "ABSTAIN: Overbought RSI-14 (>=75)"
        elif trend_ok:
            target_pos = 1
            reason = "TRADE: Trend + Sentiment + Prosody aligned"
        else:
            target_pos = 0
            reason = "ABSTAIN: Below 20d trend filter"

        # Next-open to following-open execution return (realistic fill, zero look-ahead)
        entry_px = bar_entry.get("open") or bar_entry["close"]
        exit_px = bar_exit.get("open") or bar_exit["close"]
        stock_ret = (exit_px / entry_px - 1.0) if entry_px and entry_px > 0 else 0.0

        spy_entry = spy_by_date.get(exec_date)
        spy_exit = spy_by_date.get(bar_exit["date"])
        if spy_entry and spy_exit:
            s_in = spy_entry.get("open") or spy_entry["close"]
            s_out = spy_exit.get("open") or spy_exit["close"]
            spy_ret = (s_out / s_in - 1.0) if s_in and s_in > 0 else 0.0
        else:
            spy_ret = 0.0

        turnover = abs(target_pos - prev_pos)
        if turnover > 0:
            trade_count += 1
            trades.append({
                "date": exec_date,
                "action": "ENTER LONG" if target_pos == 1 else "EXIT TO CASH",
                "execution_price": round(entry_px, 2),
                "reason": reason,
            })

        net_strat_ret = (target_pos * stock_ret) - (turnover * fee_rate)
        if target_pos == 1:
            invested_days += 1
            if net_strat_ret > 0:
                winning_days += 1

        strategy_eq *= (1.0 + net_strat_ret)
        bh_eq *= (1.0 + stock_ret)
        spy_eq *= (1.0 + spy_ret)

        strat_returns.append(net_strat_ret)
        bh_returns.append(stock_ret)
        spy_returns.append(spy_ret)
        strat_curve.append(strategy_eq)
        bh_curve.append(bh_eq)
        spy_curve.append(spy_eq)

        prev_pos = target_pos
        series.append({
            "date": exec_date,
            "strategy_equity": round(strategy_eq * 100.0, 2),
            "buy_hold_equity": round(bh_eq * 100.0, 2),
            "benchmark_equity": round(spy_eq * 100.0, 2),
            "position": target_pos,
            "reason": reason,
            "strat_ret": round(net_strat_ret, 8),
            "bh_ret": round(stock_ret, 8),
            "spy_ret": round(spy_ret, 8),
        })

    _, strat_dds = _max_drawdown(strat_curve)
    _, bh_dds = _max_drawdown(bh_curve)
    for row, s_dd, b_dd in zip(series, strat_dds, bh_dds):
        row["strategy_drawdown"] = round(s_dd * 100.0, 2)
        row["buy_hold_drawdown"] = round(b_dd * 100.0, 2)

    strat_metrics = _performance_summary(strat_returns, strat_curve)
    bh_metrics = _performance_summary(bh_returns, bh_curve)
    spy_metrics = _performance_summary(spy_returns, spy_curve)
    sessions_count = len(series)

    return {
        "ticker": symbol,
        "company": company["name"],
        "sector": company["sector"],
        "period": period,
        "sessions_evaluated": sessions_count,
        "start_date": series[0]["date"] if series else None,
        "end_date": series[-1]["date"] if series else None,
        "config": {
            "fee_bps": fee_bps,
            "use_news_gate": use_news_gate,
            "use_voice_veto": use_voice_veto,
            "execution_convention": "Signal computed after close[t]; executed at open[t+1] to open[t+2].",
        },
        "metrics": {
            "strategy": {
                **strat_metrics,
                "exposure": round(invested_days / sessions_count, 4) if sessions_count else 0.0,
                "win_rate": round(winning_days / invested_days, 4) if invested_days else 0.0,
                "trade_count": trade_count,
            },
            "buy_and_hold": bh_metrics,
            "benchmark_spy": spy_metrics,
        },
        "series": series,
        "recent_trades": trades[-25:][::-1],
        "limitations": [
            "Historical simulation only; past simulated performance does not guarantee future results.",
            "News and Voice Sentiment gates apply only to dates where persisted local records exist (no historical news archive is fabricated).",
            "Adjusted Yahoo Finance daily bars may reflect later corporate action revisions.",
        ],
    }


def run_portfolio_backtest(
    session: Session,
    tickers: list[str],
    *,
    period: str = "1y",
    fee_bps: float = 10.0,
    use_news_gate: bool = True,
    use_voice_veto: bool = True,
) -> dict[str, Any]:
    """Run an equal-slot multi-stock walk-forward portfolio simulation across common sessions."""
    cleaned = [t.strip().upper() for t in tickers if t.strip()]
    unique = list(dict.fromkeys(cleaned))
    if not 2 <= len(unique) <= 6:
        raise ValueError("Select between 2 and 6 distinct company tickers for portfolio backtesting.")

    per_ticker = {
        sym: run_walk_forward_backtest(
            session,
            sym,
            period=period,
            fee_bps=fee_bps,
            use_news_gate=use_news_gate,
            use_voice_veto=use_voice_veto,
        )
        for sym in unique
    }

    date_sets = [{row["date"] for row in res["series"]} for res in per_ticker.values()]
    common_dates = sorted(set.intersection(*date_sets)) if date_sets else []
    if len(common_dates) < 10:
        raise ValueError("Insufficient overlapping trading sessions across selected tickers.")

    by_ticker_date = {
        sym: {row["date"]: row for row in res["series"]}
        for sym, res in per_ticker.items()
    }

    n_slots = float(len(unique))
    port_eq = 1.0
    bh_eq = 1.0
    spy_eq = 1.0
    port_rets: list[float] = []
    bh_rets: list[float] = []
    spy_rets: list[float] = []
    port_curve: list[float] = []
    bh_curve: list[float] = []
    spy_curve: list[float] = []
    series: list[dict[str, Any]] = []
    active_slots_sum = 0
    winning_days = 0

    for dt in common_dates:
        day_port_ret = sum(by_ticker_date[sym][dt]["strat_ret"] for sym in unique) / n_slots
        day_bh_ret = sum(by_ticker_date[sym][dt]["bh_ret"] for sym in unique) / n_slots
        day_spy_ret = by_ticker_date[unique[0]][dt]["spy_ret"]
        active_count = sum(by_ticker_date[sym][dt]["position"] for sym in unique)

        active_slots_sum += active_count
        if active_count > 0 and day_port_ret > 0:
            winning_days += 1

        port_eq *= (1.0 + day_port_ret)
        bh_eq *= (1.0 + day_bh_ret)
        spy_eq *= (1.0 + day_spy_ret)

        port_rets.append(day_port_ret)
        bh_rets.append(day_bh_ret)
        spy_rets.append(day_spy_ret)
        port_curve.append(port_eq)
        bh_curve.append(bh_eq)
        spy_curve.append(spy_eq)

        series.append({
            "date": dt,
            "strategy_equity": round(port_eq * 100.0, 2),
            "buy_hold_equity": round(bh_eq * 100.0, 2),
            "benchmark_equity": round(spy_eq * 100.0, 2),
            "active_positions": active_count,
        })

    _, port_dds = _max_drawdown(port_curve)
    _, bh_dds = _max_drawdown(bh_curve)
    for row, p_dd, b_dd in zip(series, port_dds, bh_dds):
        row["strategy_drawdown"] = round(p_dd * 100.0, 2)
        row["buy_hold_drawdown"] = round(b_dd * 100.0, 2)

    sessions_count = len(common_dates)
    total_trades = sum(res["metrics"]["strategy"].get("trade_count", 0) for res in per_ticker.values())

    return {
        "tickers": unique,
        "period": period,
        "sessions_evaluated": sessions_count,
        "start_date": common_dates[0],
        "end_date": common_dates[-1],
        "config": {
            "fee_bps": fee_bps,
            "use_news_gate": use_news_gate,
            "use_voice_veto": use_voice_veto,
            "allocation": f"Equal-slot ({100 / len(unique):.1f}% max weight per stock; ABSTAIN slots remain in cash).",
        },
        "metrics": {
            "strategy": {
                **_performance_summary(port_rets, port_curve),
                "exposure": round(active_slots_sum / (sessions_count * len(unique)), 4),
                "win_rate": round(winning_days / sessions_count, 4) if sessions_count else 0.0,
                "trade_count": total_trades,
            },
            "buy_and_hold": _performance_summary(bh_rets, bh_curve),
            "benchmark_spy": _performance_summary(spy_rets, spy_curve),
        },
        "constituents": [
            {
                "ticker": sym,
                "company": res["company"],
                "strategy_return": res["metrics"]["strategy"]["total_return"],
                "buy_hold_return": res["metrics"]["buy_and_hold"]["total_return"],
                "max_drawdown": res["metrics"]["strategy"]["max_drawdown"],
                "exposure": res["metrics"]["strategy"].get("exposure", 0.0),
            }
            for sym, res in per_ticker.items()
        ],
        "series": series,
        "limitations": [
            "Equal-slot portfolio allocates 1/N capital per constituent; vetoed constituents sit in zero-yield cash.",
            "Historical simulation only; past simulated performance does not guarantee future results.",
        ],
    }
