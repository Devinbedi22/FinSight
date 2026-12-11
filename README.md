# FinSight — Multimodal Financial Intelligence & Decision-Support Platform

FinSight is a full-stack S&P 500 financial research and decision-support platform combining live market data, SEC EDGAR regulatory filings, automated financial-news NLP, executive voice prosody analysis, and bias-free walk-forward strategy backtesting.

> **Research Scope:** FinSight is an experimental market intelligence and decision-support workspace, not a live brokerage execution tool or personalized investment advisor.

---

## Key Features

### 1. Market & Equity Analytics
- **Market Overview (`/dashboard`)**: Live S&P 500 snapshot, daily gainers/losers breadth, delayed adjusted closes (`yfinance`), and newest persisted stories.
- **Company Directory & Deep Dive (`/companies`, `/companies/[ticker]`)**:
  - Interactive adjusted OHLCV charts (`1mo`, `3mo`, `6mo`, `1y`, `5y`, `max`).
  - **Technical Market Context**: RSI-14, SMA-20/50/200, EMA-12/26/50, MACD, Bollinger Bands, ATR-14, historical volatility, and rule-based market regimes (`uptrend`, `downtrend`, `high_volatility`, `range_bound`).
  - **SEC EDGAR Fundamentals**: Audited 10-K/10-Q metrics (Revenue, Net Income, EPS, Free Cash Flow, P/E, ROE, Debt/Equity) with filing-date and period provenance.
  - **Event Study**: Observed post-news excess returns over 1, 5, and 20 trading sessions vs. `SPY`.
- **Multi-Company Comparison (`/compare`)**: Side-by-side normalized return curves, volatility, max drawdown, fundamentals, and market regimes for 2–4 S&P 500 companies.
- **Personal Watchlist (`/watchlist`)**: Browser-local (`localStorage`) watchlist with live daily quotes and on-demand technical context.

### 2. Financial News & ML Pipeline
- **Automated Ingestion**: `APScheduler` polls Google News RSS every 15 minutes (`news_articles` in SQLite/PostgreSQL) with canonical URL deduplication and fallback curated seeding (`news_seed.py`) when the database is empty.
- **Relevance Screening (`stocky-ai/fin-impact-xlmr`)**: Scores stories from `0–10` for market relevance.
- **Company Entity Linking (`stocky-ai/stock-predictor-scratch` + issuer rules)**: Matches S&P 500 and Nasdaq Trader active symbols (falls back to explicit issuer matching when Stocky artifacts are absent).
- **Headline Sentiment (`ProsusAI/finbert`)**: Bounded asynchronous background worker computing `positive` / `negative` / `neutral` probabilities with one-click retry on `/news` and `/companies/[ticker]`.
- **30-Day Return Forecast (`techandy42/FinancialBERT Model v2`)**: Applies a pretrained regression head over top-ranked company news descriptions to plot a single experimental 30-day expected return and forecast price.
- **Corporate Event Signals (`/events`)**: Explainable headline pattern extraction (`earnings_announcement`, `guidance`, `merger_acquisition`, `regulatory_development`, `product_launch`, `management_change`).

### 3. Voice & Executive Sentiment Lab (`/voice` & Company Pages)
- **Acoustic Prosody Extraction (`app/ml/voice_sentiment.py`)**: Extracts fundamental pitch ($F_0$ via autocorrelation), RMS energy dynamics, silent pause ratios, zero-crossing rate, and spectral centroid to compute **Confidence**, **Stress/Hesitation**, **Valence**, and **Arousal**.
- **Multimodal Tone Divergence Alerts**: Fuses FinBERT text polarity with acoustic prosody (`VOICE_FUSION_ALPHA = 0.55`) and flags **Tone Mismatch Warnings** when optimistic statements contradict elevated vocal stress.
- **Live Browser Microphone Capture & Waveform**: Record directly in the browser (encoded client-side as 16-bit mono PCM WAV) with a real-time `<canvas>` waveform, Web Speech API live dictation, and a **Second-by-Second Acoustic Prosody Timeline** (`2s` chunks).
- **Quarter-over-Quarter Executive Trend**: Interactive Recharts confidence vs. stress timeline across indexed earnings calls (4-quarter seeded benchmarks for `NVDA`, `AAPL`, `TSLA`, and `MSFT`, plus custom WAV uploads for any S&P 500 ticker).

### 4. Decision-Support Strategy, Backtester & Exports
- **Multi-Factor Signal Gate & Walk-Forward Backtester (`/backtesting`)**:
  - Combines Technical Regime, FinBERT News Polarity, FinancialBERT 30d Forecast, and Voice Prosody Vetoes into a **`TRADE` / `WATCH` / `ABSTAIN`** decision with a `0–100` conviction score.
  - Simulates **Single-Stock** and **Multi-Stock Equal-Slot Portfolio (2–6 tickers)** backtests with zero look-ahead bias (signal evaluated after `close[t]`, executed at `open[t+1]` to `open[t+2]`, with configurable `fee_bps` slippage), normalized equity curves, underwater drawdowns, and `SPY`/Buy-and-Hold benchmarks.
- **Evidence-Grounded Research Assistant (`/research`)**: Multi-turn deterministic Q&A (or optional OpenAI-compatible LLM with strict numeric and citation validation), browser voice dictation (**Speak**), and **Export `.md`** briefs.
- **Institutional PDF Tear Sheet (`GET /api/v1/companies/{ticker}/tear-sheet.pdf`)**: One-click ReportLab PDF brief summarizing quotes, technical regime, decision gates, voice prosody, SEC fundamentals, and FinBERT headlines.

---

## Architecture & Repository Layout

```text
FinSight/
├── backend/
│   ├── alembic/                  # Database migrations (01 news -> 07 voice_analyses)
│   ├── app/
│   │   ├── api/v1/               # FastAPI routers: news, comparison, research, voice, strategy
│   │   ├── core/                 # Environment settings (config.py)
│   │   ├── db/                   # SQLAlchemy models (NewsArticle, IngestionState, VoiceAnalysis)
│   │   ├── ml/                   # finbert, financialbert, financial_relevance, stocky, voice_sentiment
│   │   ├── research/             # Phase 5A-5E point-in-time forecasting & tracking framework
│   │   └── services/             # market, market_context, fundamentals, news, voice_sentiment, strategy, tear_sheet
│   ├── evaluations/              # Offline Phase 5A-5E research evaluation scripts & docs
│   ├── tests/                    # Pytest integration & unit test suite (164 tests)
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── app/(workspace)/          # Next.js App Router pages (dashboard, news, companies, compare, voice, research, events, backtesting, predictions, watchlist)
│   ├── components/               # charts, voice-sentiment, company-search, global-search, shell, ui, watchlist
│   ├── lib/                      # audio-recorder (browser WAV encoder), watchlist store
│   └── Dockerfile
├── docs/                         # PROJECT_AUDIT.md, research-llm.md
└── docker-compose.yml            # PostgreSQL 16 + FastAPI backend + Next.js frontend
```

---

## Run Locally

Requires **Python 3.11+** and **Node.js 20.9+**.

### 1. Backend Setup
```bash
cd FinSight/backend
python -m pip install -e ".[dev]"
cp .env.example .env
# Edit .env to set SEC_USER_AGENT="YourAppName your-email@domain.com"
```

*(Optional for FinancialBERT Model v2 30-day forecasts)* Ensure the regression checkpoint is present at `backend/app/ml/artifacts/financialbert/model_regressor_weight_v2.pth`:
```bash
mkdir -p app/ml/artifacts/financialbert
curl -L "https://drive.google.com/uc?export=download&id=1g-HDbEMdaMrWHFKxjE7UmLu_Tf8kwhqB" \
  -o app/ml/artifacts/financialbert/model_regressor_weight_v2.pth
```

Start the FastAPI backend (SQLite initializes automatically via Alembic or startup):
```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend Setup
```bash
cd FinSight/frontend
npm ci
npm run dev
```

Open **[http://localhost:3000](http://localhost:3000)** (API docs at **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**).

### 3. Run with Docker Compose (PostgreSQL + Backend + Frontend)
```bash
cd FinSight
docker compose up --build
```
*(Note: The backend runs with `--workers 1` so the in-process `APScheduler` RSS worker and quote cache stay consistent).*

---

## API Reference (`/api/v1`)

For the complete endpoint inventory, request/response contracts, and data-flow diagram, see the [API and service communication contract](.github/modernize/assessment/engines/facts/api-service-contracts.md).

| Group | Endpoint | Method | Purpose |
| :--- | :--- | :---: | :--- |
| **Health** | `/health` | `GET` | Backend liveness check |
| **Universe & Companies** | `/universe/sp500`, `/universe/us-listed` | `GET` | S&P 500 directory & Nasdaq Trader active symbols |
| | `/companies`, `/companies/{ticker}` | `GET` | Searchable S&P 500 rows with latest `yfinance` daily quotes |
| | `/companies/{ticker}/history?period=1y` | `GET` | Adjusted daily OHLCV (`1mo`, `3mo`, `6mo`, `1y`, `5y`, `max`) |
| | `/companies/{ticker}/fundamentals` | `GET` | SEC EDGAR CompanyFacts with filing provenance |
| | `/companies/{ticker}/market-context` | `GET` | Technical indicators (RSI, SMA, EMA, MACD, Bollinger) & regime |
| | `/companies/{ticker}/event-study` | `GET` | Post-news abnormal excess returns (`1`, `5`, `20` sessions) |
| | `/companies/{ticker}/prediction` | `GET` | FinancialBERT Model v2 30-day expected return & forecast |
| | `/companies/{ticker}/tear-sheet.pdf` | `GET` | Printable ReportLab PDF research brief |
| | `/companies/compare?tickers=...&period=1y` | `GET` | Side-by-side comparison for 2–4 companies vs. `SPY` |
| **News & Events** | `/news`, `/news/{id}`, `/news/{id}/sentiment/retry` | `GET`/`POST` | Cursor-paginated feed, article details, & FinBERT retry |
| | `/news/ingest`, `/news/ingestion-status` | `POST`/`GET` | Manual RSS ingest trigger & worker status |
| | `/analyze`, `/events` | `POST`/`GET` | Headline screening & pattern-extracted corporate events |
| **Voice Sentiment** | `/voice/companies/{ticker}` | `GET` | Company earnings calls & Q1–Q4 vocal prosody scores |
| | `/voice/{analysis_id}` | `GET` | Speaker diarization segments & 2s acoustic timeline |
| | `/voice/upload` | `POST` | Multipart WAV/PCM upload for prosody & FinBERT fusion |
| **Strategy & Backtest** | `/strategy/signal/{ticker}` | `GET` | Live `TRADE` / `WATCH` / `ABSTAIN` decision gate & conviction |
| | `/strategy/backtest/{ticker}` | `GET` | Single-stock walk-forward simulation (`6mo`, `1y`, `5y`) |
| | `/strategy/portfolio-backtest` | `GET` | Equal-slot 2–6 ticker portfolio walk-forward simulation |
| **Research** | `/research/ask`, `/research/status` | `POST`/`GET` | Evidence-grounded multi-turn research Q&A & LLM status |

---

## Verification & Testing

```bash
# Backend (164 unit & integration contract tests)
cd FinSight/backend
python -m pytest -q

# Frontend (TypeScript, watchlist store tests, & Next.js production build)
cd FinSight/frontend
npm run typecheck
npm run test:watchlist
npm run build
```

---

## Data & Research Limitations

- **Market Data**: Yahoo Finance access via `yfinance` provides unofficial, delayed adjusted daily bars (not real-time tick data) and can revise retrospectively on corporate actions.
- **SEC EDGAR**: Requires a valid contact email in `SEC_USER_AGENT` inside `backend/.env`; missing XBRL tags remain empty rather than estimated.
- **News & Events**: Google News RSS may rate-limit (`HTTP 429`); curated seed stories (`news_seed.py`) populate an empty DB. Corporate events use explainable headline regex patterns (`novelty_status: "not_available"`).
- **Voice Uploads**: Server-side decoding supports uncompressed WAV / raw 16-bit PCM (browser microphone capture encodes 16-bit PCM WAV natively); compressed `.mp3`/`.m4a` requires external transcoding to WAV.
- **Forecasts & Backtesting**: `FinancialBERT Model v2` produces an uncalibrated single point estimate. `/strategy/backtest/{ticker}` and `/strategy/portfolio-backtest` simulate after-close rules with next-open entries and exits, a configurable fee, and optional dated news/voice vetoes; they do not replay the live FinancialBERT gate.

For the separation between live inference, decision-support backtesting, and the Phase 5A–5E research evaluations, see the [model and evaluation methodology](docs/model-methodology.md).

---

## Technology Stack & UI

| Component | Technology |
|---|---|
| **Frontend** | Next.js, React, TypeScript, Tailwind CSS (Smoky Amethyst dark UI), Recharts |
| **Backend** | Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, APScheduler, ReportLab |
| **Database** | SQLite (local) / PostgreSQL 16 (Docker Compose) |
| **Market & Filing Data** | Yahoo Finance (`yfinance`), SEC EDGAR CompanyFacts, Google News RSS, Nasdaq Trader |
| **ML & NLP Models** | `ProsusAI/finbert`, `stocky-ai/fin-impact-xlmr`, `stocky-ai/stock-predictor-scratch`, `FinancialBERT Model v2`, Acoustic Prosody |

## License

This project is licensed under the MIT License (see [LICENSE](LICENSE)).
