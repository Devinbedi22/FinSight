"""Institutional PDF tear sheet generator powered by ReportLab."""

from __future__ import annotations

from datetime import datetime, timezone
import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import NewsArticle
from app.ml.financialbert import predict_expected_return
from app.services.fundamentals import get_company_fundamentals
from app.services.market import get_company_market_row
from app.services.market_context import get_company_market_context
from app.services.news import rerank_company_news, review_stored_article
from app.services.strategy import evaluate_decision_support_signal
from app.services.voice_sentiment import get_company_voice_sentiment


def _fmt_currency(value: float | None) -> str:
    if value is None:
        return "Unavailable"
    abs_val = abs(value)
    if abs_val >= 1e12:
        return f"${value / 1e12:.2f}T"
    if abs_val >= 1e9:
        return f"${value / 1e9:.2f}B"
    if abs_val >= 1e6:
        return f"${value / 1e6:.2f}M"
    return f"${value:,.2f}"


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "Unavailable"
    return f"{value * 100:+.2f}%"


def build_company_tear_sheet_pdf(session: Session, ticker: str) -> bytes:
    """Compile FinSight's multimodal research signals into a printable PDF brief."""
    symbol = ticker.upper()
    signal = evaluate_decision_support_signal(session, symbol)
    profile = get_company_market_row(symbol) or {"ticker": symbol, "name": signal["company"], "sector": signal["sector"]}

    context: dict[str, Any] | None = None
    try:
        context = get_company_market_context(symbol)
    except Exception:
        context = None

    voice_data = get_company_voice_sentiment(session, symbol)
    latest_voice = voice_data.get("latest_call")

    # Fundamentals (best-effort; skipped cleanly if SEC_USER_AGENT fails)
    fundamentals_metrics: dict[str, Any] = {}
    try:
        if get_settings().sec_user_agent and "@" in (get_settings().sec_user_agent or ""):
            fund = get_company_fundamentals(
                symbol,
                latest_price=profile.get("price"),
                latest_price_as_of=profile.get("quote_time"),
            )
            fundamentals_metrics = fund.get("metrics", {})
    except Exception:
        fundamentals_metrics = {}

    # Top company news & FinancialBERT forecast
    articles = session.scalars(
        select(NewsArticle).where(NewsArticle.published_at.is_not(None)).order_by(desc(NewsArticle.published_at)).limit(300)
    ).all()
    matched_news = []
    for art in articles:
        reviewed = review_stored_article(art, refresh_usefulness=False)
        cand = next((c for c in (reviewed.ticker_candidates or []) if str(c.get("ticker", "")).upper() == symbol), None)
        if cand:
            matched_news.append({
                "id": reviewed.id,
                "title": reviewed.title,
                "description": reviewed.summary or reviewed.title,
                "sentiment": reviewed.sentiment or reviewed.sentiment_status,
                "source": reviewed.source,
                "relevance_score": cand.get("relevance_score"),
                "explicit_company_mention": bool(cand.get("entity_mentioned")),
            })
    forecast: dict[str, Any] | None = None
    if matched_news:
        selected = rerank_company_news(signal["company"], matched_news, 5)
        forecast = predict_expected_return(". ".join(item["description"] for item in selected))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch, topMargin=0.55 * inch, bottomMargin=0.55 * inch)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("FSHeading", parent=styles["Heading1"], fontSize=18, textColor=colors.HexColor("#1e1b4b"), spaceAfter=4)
    sub_style = ParagraphStyle("FSSub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"), spaceAfter=12)
    sec_style = ParagraphStyle("FSSec", parent=styles["Heading2"], fontSize=11, textColor=colors.HexColor("#312e81"), spaceBefore=10, spaceAfter=6)
    body_style = ParagraphStyle("FSBody", parent=styles["Normal"], fontSize=9, leading=13, textColor=colors.HexColor("#1e293b"))
    muted_style = ParagraphStyle("FSMuted", parent=styles["Normal"], fontSize=8, leading=11, textColor=colors.HexColor("#64748b"))

    story: list[Any] = [
        Paragraph(f"FinSight Research Tear Sheet — {signal['company']} ({symbol})", title_style),
        Paragraph(
            f"Sector: {signal['sector']} &nbsp;|&nbsp; Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} "
            f"&nbsp;|&nbsp; Decision Gate: <b>{signal['decision']}</b> (Conviction {signal['conviction_score']}/100)",
            sub_style,
        ),
    ]

    # Market Snapshot Table
    price_val = f"${profile['price']:.2f}" if profile.get("price") is not None else "Unavailable"
    chg_val = _fmt_pct(profile.get("change_percent"))
    regime_val = context["regime"]["label"].replace("_", " ").title() if context else "Unavailable"
    rsi_val = f"{context['indicators']['rsi_14']['value']:.1f}" if context and context["indicators"]["rsi_14"]["value"] is not None else "Unavailable"
    exp_ret = forecast.get("expected_return") if forecast else None
    forecast_str = _fmt_pct(exp_ret) if exp_ret is not None else "Unavailable"

    snap_table = Table(
        [
            ["Latest Close", "Daily Change", "Technical Regime", "RSI-14", "30d Forecast (Exp.)"],
            [price_val, chg_val, regime_val, rsi_val, forecast_str],
        ],
        colWidths=[1.35 * inch] * 5,
    )
    snap_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#312e81")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([snap_table, Spacer(1, 8)])

    # Decision-Support Gates
    story.append(Paragraph("1. Multimodal Decision-Support Gates", sec_style))
    gate_rows = [["Gate", "Status", "Evidence Detail"]] + [
        [g["gate"], g["status"].upper(), Paragraph(g["detail"], body_style)] for g in signal["gates"]
    ]
    gate_table = Table(gate_rows, colWidths=[1.7 * inch, 0.9 * inch, 4.6 * inch])
    gate_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([gate_table, Spacer(1, 6)])

    # Voice Sentiment Section
    story.append(Paragraph("2. Executive Vocal Prosody & Tone Divergence", sec_style))
    if latest_voice:
        voice_summary = (
            f"<b>Latest Call:</b> {latest_voice['title']} ({latest_voice['call_date'][:10]}) &nbsp;|&nbsp; "
            f"<b>Sentiment:</b> {latest_voice['overall_sentiment'].upper()} &nbsp;|&nbsp; "
            f"<b>Confidence:</b> {latest_voice['confidence_score'] * 100:.0f}% &nbsp;|&nbsp; "
            f"<b>Stress:</b> {latest_voice['stress_score'] * 100:.0f}% &nbsp;|&nbsp; "
            f"<b>Multimodal Score:</b> {latest_voice['multimodal_score']:+.2f}"
        )
        story.append(Paragraph(voice_summary, body_style))
        if latest_voice.get("tone_mismatch") and latest_voice.get("mismatch_warning"):
            story.append(Paragraph(f"<font color='#b45309'><b>Alert:</b> {latest_voice['mismatch_warning']}</font>", body_style))
    else:
        story.append(Paragraph("No earnings call audio recordings indexed for this ticker yet.", body_style))

    # SEC Fundamentals Section
    story.append(Paragraph("3. SEC EDGAR Audited Fundamentals", sec_style))
    if fundamentals_metrics:
        rev = fundamentals_metrics.get("revenue")
        ni = fundamentals_metrics.get("net_income")
        eps = fundamentals_metrics.get("eps")
        pe = fundamentals_metrics.get("pe_ratio")
        roe = fundamentals_metrics.get("return_on_equity")
        fund_table = Table(
            [
                ["Revenue", "Net Income", "Diluted EPS", "P/E Ratio", "Return on Equity"],
                [
                    _fmt_currency(rev.get("value") if rev else None),
                    _fmt_currency(ni.get("value") if ni else None),
                    f"${eps['value']:.2f}" if eps and eps.get("value") is not None else "Unavailable",
                    f"{pe['value']:.2f}x" if pe and pe.get("value") is not None else "Unavailable",
                    _fmt_pct(roe.get("value") if roe else None),
                ],
            ],
            colWidths=[1.44 * inch] * 5,
        )
        fund_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(fund_table)
    else:
        story.append(Paragraph("SEC EDGAR metrics unavailable (ensure SEC_USER_AGENT is configured with contact email).", body_style))

    # Recent FinBERT Headlines
    story.append(Paragraph("4. Recent Linked Headlines (FinBERT)", sec_style))
    if matched_news:
        for item in matched_news[:4]:
            story.append(Paragraph(f"• [{str(item['sentiment']).upper()}] {item['title']} <i>({item['source']})</i>", body_style))
    else:
        story.append(Paragraph("No stored company-linked articles available.", body_style))

    story.extend([
        Spacer(1, 12),
        Paragraph(
            "Disclaimer: Generated by FinSight for academic research and decision-support only. "
            "Experimental forecasts, news sentiment, and acoustic prosody indices do not constitute investment advice.",
            muted_style,
        ),
    ])
    doc.build(story)
    return buf.getvalue()
