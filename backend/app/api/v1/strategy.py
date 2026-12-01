"""Decision-support signal gating, walk-forward backtesting, and PDF tear sheet API."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.strategy import (
    evaluate_decision_support_signal,
    run_portfolio_backtest,
    run_walk_forward_backtest,
)
from app.services.tear_sheet import build_company_tear_sheet_pdf

router = APIRouter()


@router.get("/strategy/signal/{ticker}")
def get_strategy_signal(ticker: str, session: Session = Depends(get_db)) -> dict:
    """Evaluate FinSight's multi-factor decision-support gate for a company."""
    try:
        return evaluate_decision_support_signal(session, ticker)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Strategy signal unavailable: {exc}") from exc


@router.get("/strategy/backtest/{ticker}")
def get_strategy_backtest(
    ticker: str,
    period: str = Query(default="1y", pattern="^(6mo|1y|5y)$"),
    fee_bps: float = Query(default=10.0, ge=0.0, le=100.0),
    use_news_gate: bool = Query(default=True),
    use_voice_veto: bool = Query(default=True),
    session: Session = Depends(get_db),
) -> dict:
    """Run a point-in-time walk-forward backtest against buy-and-hold and SPY."""
    try:
        return run_walk_forward_backtest(
            session,
            ticker,
            period=period,
            fee_bps=fee_bps,
            use_news_gate=use_news_gate,
            use_voice_veto=use_voice_veto,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Strategy backtest unavailable: {exc}") from exc


@router.get("/strategy/portfolio-backtest")
def get_portfolio_backtest(
    tickers: str = Query(min_length=3, max_length=60, description="Comma-separated S&P 500 tickers (2 to 6)."),
    period: str = Query(default="1y", pattern="^(6mo|1y|5y)$"),
    fee_bps: float = Query(default=10.0, ge=0.0, le=100.0),
    use_news_gate: bool = Query(default=True),
    use_voice_veto: bool = Query(default=True),
    session: Session = Depends(get_db),
) -> dict:
    """Run an equal-slot multi-stock walk-forward portfolio simulation."""
    requested = [item.strip().upper() for item in tickers.split(",") if item.strip()]
    try:
        return run_portfolio_backtest(
            session,
            requested,
            period=period,
            fee_bps=fee_bps,
            use_news_gate=use_news_gate,
            use_voice_veto=use_voice_veto,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Portfolio backtest unavailable: {exc}") from exc


@router.get("/companies/{ticker}/tear-sheet.pdf")
def download_company_tear_sheet(ticker: str, session: Session = Depends(get_db)) -> Response:
    """Generate and stream a printable PDF research brief for one company."""
    symbol = ticker.upper()
    try:
        pdf_bytes = build_company_tear_sheet_pdf(session, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not generate PDF tear sheet: {exc}") from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="FinSight_{symbol}_Research_Brief.pdf"'},
    )
