# FinSight — Project Architecture & Technical Audit

**Audit scope:** Current state of the FinSight repository (`backend/`, `frontend/`, `docker-compose.yml`, and `docs/`). This document reflects directly observed modules, endpoints, database tables, and verified test suites.

> **Documentation references:** The current route inventory and request flows are maintained in the [API and service communication contract](../.github/modernize/assessment/engines/facts/api-service-contracts.md). The [model and evaluation methodology](model-methodology.md) distinguishes live inference, the decision-support backtester, and the separate Phase 5A–5E research experiments.

---

## Executive Summary

FinSight has evolved from an early news-retrieval POC into a full-stack **multimodal financial research and decision-support platform** spanning four integrated layers:

1. **Data & Ingestion Layer**: Automated Google News RSS polling (`APScheduler`) with canonical URL deduplication, curated empty-DB fallback seeding (`news_seed.py`), S&P 500 & Nasdaq Trader symbol directories (`universe.py`), Yahoo Finance daily OHLCV (`market.py`), and SEC EDGAR CompanyFacts (`fundamentals.py`).
2. **ML & Signal Layer**:
   - `ProsusAI/finbert` asynchronous sentiment classifier (`sentiment.py` / `finbert.py`)
   - `stocky-ai/fin-impact-xlmr` financial relevance regressor (`financial_relevance.py`)
   - `stocky-ai/stock-predictor-scratch` candidate retrieval with explicit issuer-alias fallback (`stocky.py` / `news.py`)
   - `techandy42/FinancialBERT Model v2` 30-day return regression head (`financialbert.py`)
   - Acoustic prosody & multimodal voice-text divergence engine (`ml/voice_sentiment.py` & `services/voice_sentiment.py`)
3. **Decision-Support & Analytics Layer**:
   - Point-in-time technical indicators & regime classifier + post-news event studies (`market_context.py`)
   - Multi-company normalized benchmarking (`comparison.py`)
   - Evidence-grounded Q&A assistant with strict citation/numeric validation (`research_assistant.py` & `research_llm.py`)
   - Multi-factor `TRADE` / `WATCH` / `ABSTAIN` gate, single-stock & multi-stock walk-forward backtesting (`strategy.py`), and ReportLab PDF tear sheet generation (`tear_sheet.py`)
4. **Frontend Workspace & Containers**: Full Next.js App Router workspace (14 routes) and full-stack Docker Compose (`db`, `backend`, `frontend`).

```mermaid
flowchart LR
    subgraph External["External & Local Inputs"]
        RSS["Google News RSS / Seed"]
        SP["S&P 500 CSV & Nasdaq Dir"]
        YF["Yahoo Finance (yfinance)"]
        SEC["SEC EDGAR CompanyFacts"]
        MIC["Browser Mic / WAV Upload"]
    end

    subgraph Backend["FastAPI Backend (/api/v1)"]
        SCHED["APScheduler + News Service"]
        NLP["XLM-R + Stocky + FinBERT + FinancialBERT v2"]
        VOICE["Acoustic Prosody + Multimodal Fusion"]
        TECH["Technical Context, Event Study & SEC"]
        STRAT["Decision Gate + Walk-Forward Backtester + PDF"]
        RES["Evidence-Grounded Research Assistant"]
    end

    DB[("SQLAlchemy (SQLite / PostgreSQL)<br/>news_articles, ingestion_state, voice_analyses")]

    subgraph Frontend["Next.js Workspace (App Router)"]
        DASH["/dashboard & /companies"]
        NEWS["/news & /events"]
        DETAIL["/companies/[ticker] + PDF Export"]
        VOICELAB["/voice (Mic, Waveform, Q1-Q4 Trend)"]
        BT["/backtesting (Single & Portfolio)"]
        QNA["/research (Voice Input & .md Export)"]
        COMP["/compare & /watchlist"]
    end

    RSS --> SCHED --> NLP --> DB
    SP --> TECH
    YF --> TECH
    SEC --> TECH
    MIC --> VOICE --> DB
    DB --> STRAT
    NLP --> STRAT
    TECH --> STRAT
    VOICE --> STRAT
    STRAT --> BT
    DB --> NEWS
    TECH --> DETAIL
    VOICE --> VOICELAB
    TECH --> COMP
    STRAT --> DETAIL
    DB --> RES --> QNA
```

---

## Implemented Capabilities Matrix

| Capability | Status | Implementation & Evidence |
|---|---|---|
| **FinBERT headline sentiment** | **Implemented & active** | `app/ml/finbert.py` + bounded `ThreadPoolExecutor` in `app/services/sentiment.py`; retry endpoint at `POST /api/v1/news/{id}/sentiment/retry`. |
| **Financial relevance scoring** | **Implemented & active** | `app/ml/financial_relevance.py` (`stocky-ai/fin-impact-xlmr`, 0–10 score, threshold `0.55`). |
| **Company/entity disambiguation** | **Implemented (with fallback)** | `app/ml/stocky.py` + `_explicitly_named_companies` in `services/news.py`; gracefully falls back to alias/ticker rules when Stocky weights are absent. |
| **Canonical URL deduplication** | **Implemented & active** | `canonicalize_news_url()` strips UTM/tracking params and enforces unique constraints on `news_articles`. |
| **Corporate event signals** | **Implemented (heuristic)** | Regex headline matcher (`_EVENT_PATTERNS`) extracts earnings, guidance, M&A, regulatory, product launches, and management changes (`novelty_status` explicitly `"not_available"`). |
| **Voice sentiment & tone mismatch** | **Implemented & active** | `app/ml/voice_sentiment.py` extracts pitch ($F_0$), RMS energy, pause ratio, ZCR, spectral centroid, and 2s acoustic timelines; detects optimistic-text vs. stressed-voice divergence. |
| **SEC EDGAR fundamentals** | **Implemented & active** | `app/services/fundamentals.py` queries `data.sec.gov` with rate limiting and filing provenance (requires `SEC_USER_AGENT` email in `.env`). |
| **Technical context & event studies** | **Implemented & active** | `app/services/market_context.py` computes RSI-14, SMA/EMA, MACD, Bollinger Bands, ATR-14, regimes, and 1/5/20-session excess returns. |
| **30-day return point forecast** | **Implemented (experimental)** | `app/ml/financialbert.py` loads `model_regressor_weight_v2.pth` over top-5 reranked company news descriptions. |
| **Multi-company comparison** | **Implemented & active** | `app/services/comparison.py` aligns common trading sessions for 2–4 tickers against `SPY`. |
| **Research assistant (Q&A)** | **Implemented & active** | `app/services/research_assistant.py` & `research_llm.py`; deterministic citation-backed engine plus optional OpenAI-compatible LLM narrative with numeric validation. |
| **Decision gate & walk-forward backtest** | **Implemented & active** | `app/services/strategy.py` evaluates `TRADE`/`WATCH`/`ABSTAIN` gates and runs single-stock and multi-stock (`2–6` ticker) `open[t+1]` simulations without look-ahead bias. |
| **PDF tear sheet export** | **Implemented & active** | `app/services/tear_sheet.py` renders ReportLab PDF briefs at `GET /api/v1/companies/{ticker}/tear-sheet.pdf`. |

---

## Database Schema & Migrations

Configured via SQLAlchemy 2 (`app/db/models.py`) and Alembic (`backend/alembic/versions/`):
1. `news_articles`: Persisted headlines, summaries, canonical URLs, FinBERT sentiment fields, `ticker_candidates`, `impact_predictions`, `usefulness`, and `financial_events`.
2. `ingestion_state`: Singleton poll/archive-backfill cursor and error tracking.
3. `voice_analyses` (added in `20261123_07_voice_sentiment.py`): `ticker`, `title`, `call_date`, `duration_seconds`, `overall_sentiment`, `confidence_score`, `stress_score`, `valence`, `arousal`, `multimodal_score`, `tone_mismatch` (`server_default=sa.false()`), `mismatch_warning`, and `segments` JSON.

---

## Frontend Routes Status (`frontend/app/(workspace)/`)

All primary workspace routes are implemented and active (14 routes verified in `next build`):
- `/dashboard`: Market snapshot & latest stored news.
- `/news`: Infinite-scroll news feed, sentiment charts, radar intelligence, and expandable article inspector.
- `/companies` & `/companies/[ticker]`: Searchable directory, OHLCV charts, technical context, event study, SEC fundamentals, voice card, FinBERT coverage, 30d forecast, and **PDF Brief export**.
- `/voice`: Voice Sentiment Hub with S&P 500 `CompanySearch`, 4-quarter tone trends, live browser WAV mic recorder + canvas waveform + speech dictation, and 2s prosody timeline.
- `/backtesting`: Interactive Single-Stock & Multi-Stock Portfolio (`2–6` tickers) walk-forward simulator, live Decision Gate scorecard, equity & drawdown charts, and legacy `main.ipynb` caveat audit.
- `/research`: Evidence-cited Q&A with browser voice input (`Speak`) and `.md` export.
- `/compare`: 2–4 company comparison vs. `SPY`.
- `/events`: Heuristic corporate event browser (note: `/events/[id]` renders an explicit empty-state link back to `/events`).
- `/predictions`: S&P 500 company picker linking to `/companies/[ticker]`.
- `/watchlist`: Browser `localStorage` watchlist with live quotes & context.
- `/saved`: Redirects to `/news`.

*(Note: `frontend/lib/demo-data.ts` remains only for legacy TypeScript types imported by `ui.tsx`/`cards.tsx` and is not rendered on active pages).*

---

## Known Operational & Research Boundaries

- **Single-Worker Process State**: `APScheduler`, `_quote_cache`, and `_ingestion_lock` are process-local; production deployments run `--workers 1` (`backend/Dockerfile`) unless backed by Redis/Celery.
- **Audio Decoding**: Server-side upload parses uncompressed WAV / 16-bit PCM (`_read_wav_pcm`); browser mic capture encodes 16-bit PCM WAV natively (`audio-recorder.ts`), while compressed MP3/M4A files require external conversion.
- **Heuristic Acoustic Thresholds**: Prosody metrics (`confidence_score`, `stress_score`) use engineered signal rules rather than a fine-tuned neural speech-emotion model; seeded benchmark calls for `NVDA`, `AAPL`, `TSLA`, and `MSFT` populate on first visit.
- **External Provider Limits**: Google News RSS can return `HTTP 429`; `yfinance` provides delayed unofficial bars; SEC EDGAR requires a valid `SEC_USER_AGENT` email.
- **Security Advisory Note**: The main `FinSight/frontend` checkout runs `next@16.4.0`; a verified `next@16.4.6` security upgrade with `experimental.agentUpgrade: "security"` is prepared on branch `chore/next-16.4.6-security` in the sibling worktree `FinSight-next-upgrade`.

---

## Verification Status

- **Backend**: `pytest -q` passes **164 tests** (7 subtests) covering health, news contracts, relevance/sentiment, fundamentals, market context, comparison, forecasting Phase 5A–5C, research assistant/LLM, universe fallback, voice sentiment, strategy gates, portfolio backtesting, and PDF tear sheets.
- **Frontend**: `npm run typecheck` (`0` errors), `npm run test:watchlist` (`4/4` passed), and `npm run build` (`14/14` routes compiled cleanly).
