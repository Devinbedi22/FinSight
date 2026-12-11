# API & Service Communication Contracts

FinSight exposes 27 versioned application routes under `/api/v1` and an unversioned health route. The browser communicates synchronously with the FastAPI backend; scheduled ingestion and queued sentiment inference run as background work in the backend process.

## Service Catalog

| Service | Port | Category | Purpose |
|---|---:|---|---|
| FinSight backend | 8000 | API Layer / Business | FastAPI routes, news ingestion and enrichment, market/voice/strategy services, research responses, and persistence. |
| FinSight frontend | 3000 | Client | Next.js interface that calls the backend using `NEXT_PUBLIC_API_BASE_URL`; also captures browser audio for voice analysis. |
| PostgreSQL | 5432 | Infrastructure | Compose database; local development can instead use SQLite. |
| External providers | Outbound HTTPS | External | Google News RSS, S&P 500 constituents, Nasdaq Trader listings, Yahoo Finance, Hugging Face model artifacts, SEC CompanyFacts, and optional Cohere reranking or configured research LLM. |

The backend is a modular application, not a set of independently deployed microservices. `backend/app/api/` defines HTTP routes; `services/`, `research/`, and `ml/` provide in-process operations; `db/` persists application records. Docker Compose builds and runs the database, backend, and frontend. The backend is configured for one worker so process-local scheduling and caches are shared.

## Runtime Data Flow

1. **Startup and news ingestion:** The application attempts to seed an empty news database, then optionally starts its APScheduler poller. Scheduled or manual ingestion reads Google News RSS, canonicalizes URLs, scores financial relevance, links S&P 500 candidates using Stocky and issuer-name rules, computes available per-article impact estimates, and persists the story. Eligible titles are submitted to a bounded FinBERT sentiment worker after persistence.
2. **News and company reads:** The frontend calls the versioned API. News routes read stored articles; company routes combine the current company directory with on-demand Yahoo Finance prices, SEC facts, or derived market context. The company prediction route retrieves and reranks stored company-linked news, then calls FinancialBERT Model v2 for a single point estimate.
3. **Voice analysis:** `POST /voice/upload` accepts an audio file and optional transcript. The backend extracts heuristic acoustic features, optionally classifies the transcript with FinBERT, fuses the text/vocal scores, and stores the analysis. The company voice route may seed fixed example records for selected tickers if no matching benchmark titles are present; those records are examples, not measured earnings-call evidence.
4. **Decision support and backtesting:** The signal endpoint combines technical context, processed company-news polarity, a FinancialBERT point estimate, and the latest stored voice analysis. Backtest endpoints synchronously apply historical rule gates to adjusted bars and available dated news/voice records; they compare results with buy-and-hold and SPY rather than calling a brokerage or placing orders.
5. **Research assistant:** The deterministic backend gathers current evidence. An optional OpenAI-compatible provider can narrate that evidence; citation and numeric checks remain server-side, and provider output does not fetch additional evidence.

## API Endpoints Inventory

All routes in this table are prefixed with `/api/v1`, except `GET /health`. Response descriptions are implementation-derived where a typed response model is not declared. FastAPI also exposes its generated documentation at `/docs`, `/redoc`, and `/openapi.json`.

| Service | Method | Path | Request type | Response type / behavior |
|---|---|---|---|---|
| Health | GET | `/health` | None | `HealthResponse`; process health only. |
| News | GET | `/news` | Query: `limit`, `cursor`, `before`, `sentiment`, `ticker`, `useful_only` | `NewsOut[]`; newest-first stored articles. Cursor pagination reports `X-Has-More` and, when applicable, `X-Next-Cursor`. |
| News | GET | `/news/{article_id:int}` | Integer path ID | `NewsOut`; stored article or 404. |
| News | POST | `/news/{article_id:int}/sentiment/retry` | Integer path ID | Status object indicating whether retry was queued; only failed/unavailable sentiment is retryable. |
| News | GET | `/news/{article_id}/open` | Article ID path parameter | 307 redirect to the stored source URL; hidden from the generated OpenAPI schema. |
| News | GET | `/news/ingestion-status` | None | Ingestion and cached financial-relevance model status object. |
| News | POST | `/news/ingest` | `IngestRequest` body | Ingestion result; optional ticker narrows the RSS query. |
| News | POST | `/analyze` | `AnalyzeRequest` body | Headline relevance and ticker-candidate analysis; this route does not return impact predictions. |
| News | GET | `/events` | Query: `limit`, optional `ticker` | Stored title-pattern event signals with article provenance; signals are heuristic, not verified event classifications. |
| Universe | GET | `/universe/sp500` | None | Current S&P 500 constituents and directory metadata. |
| Universe | GET | `/universe/us-listed` | Query: `refresh` | Nasdaq Trader symbol directory and retrieval metadata. |
| Companies | GET | `/companies` | Query: `limit`, `offset`, `search`, `include_quotes` | Company page and quote data. |
| Companies | GET | `/companies/{ticker}` | Ticker path parameter | One company and latest available quote, or 404 if outside the S&P 500 universe. |
| Companies | GET | `/companies/{ticker}/history` | Ticker path; query `period` | Adjusted daily OHLCV history and source/retrieval metadata. |
| Companies | GET | `/companies/{ticker}/fundamentals` | Ticker path; optional `as_of` date | Selected SEC CompanyFacts metrics and provenance. |
| Companies | GET | `/companies/{ticker}/market-context` | Ticker path; optional `as_of` date | Price-derived indicators and benchmark/sector context. |
| Companies | GET | `/companies/{ticker}/event-study` | Ticker path; optional `as_of` date | Stored company-linked news signals compared with later adjusted-price returns. |
| Companies | GET | `/companies/{ticker}/prediction` | Ticker path | Daily history, selected linked news, and an optional FinancialBERT Model v2 point forecast. |
| Comparison | GET | `/companies/compare` | Query: comma-separated `tickers` and `period` | Multi-company price comparison and S&P directory metadata. |
| Research | POST | `/research/ask` | `ResearchQuestion` body, optionally with `ResearchHistoryTurn[]` | Deterministic findings/evidence and, when configured and valid, an explanation from the optional LLM provider. |
| Research | GET | `/research/status` | None | Safe provider readiness status; does not expose credentials or the configured endpoint. |
| Voice | GET | `/voice/companies/{ticker}` | Ticker path parameter | Stored voice sentiment history; may insert seeded benchmark examples for selected tickers when absent. |
| Voice | GET | `/voice/{analysis_id}` | Integer path ID | Stored voice analysis with acoustic segments/timeline, or 404. |
| Voice | POST | `/voice/upload` | Multipart form: `ticker`, `title`, `file`, optional `transcript` | Synchronously analyzes and persists an audio clip; rejects an empty or over-25-MB file. |
| Strategy | GET | `/strategy/signal/{ticker}` | Ticker path parameter | Decision label, conviction score, and factor-gate details; decision support only, not an order. |
| Strategy | GET | `/strategy/backtest/{ticker}` | Ticker path; query `period`, `fee_bps`, `use_news_gate`, `use_voice_veto` | Single-stock simulation, benchmark metrics, equity/drawdown series, and recent simulated trades. |
| Strategy | GET | `/strategy/portfolio-backtest` | Query: `tickers` (2–6), `period`, `fee_bps`, `use_news_gate`, `use_voice_veto` | Equal-slot portfolio simulation over common dates, with strategy and benchmark series/metrics. |
| Strategy | GET | `/companies/{ticker}/tear-sheet.pdf` | Ticker path parameter | `application/pdf` attachment; a research brief or route error. |

`GET /news` uses cursor/before pagination, not an `offset` parameter. API validation errors use FastAPI's standard client-error responses; individual routes also return 404, 409, 422, 502, or 503 for the conditions described by their handlers.

## Management & Observability Endpoints

| Service | Endpoint | Purpose / custom metrics |
|---|---|---|
| FinSight backend | `GET /health` | Returns `{ "status": "ok" }`; does not test the database, model files, or external providers. |
| FinSight backend | `GET /docs`, `/redoc`, `/openapi.json` | FastAPI-generated interactive documentation and OpenAPI schema. |
| FinSight backend | `GET /api/v1/news/ingestion-status` | Reports the latest persisted ingestion state and whether the financial-relevance model is enabled/loaded. |
| FinSight backend | `GET /api/v1/research/status` | Reports safe optional research-provider readiness. |

No application metrics-export endpoint or custom Prometheus metrics were found.

## DTOs & Contracts

- `AnalyzeRequest` and `IngestRequest` are Pydantic request-body models for headline analysis and manual ingestion.
- `ResearchQuestion` and `ResearchHistoryTurn` are Pydantic request models for the research assistant and its bounded conversational context.
- `NewsOut` is the typed API response model for news records; the ORM `NewsArticle` is the persisted article entity from which it is returned.
- `HealthResponse` is the typed response model for `/health`.
- `POST /voice/upload` accepts multipart form values rather than a JSON request DTO. Voice, strategy, and tear-sheet responses are assembled as dictionaries or a PDF `Response`; no named response DTO is declared for them.
- Most company, universe, comparison, ingestion-status, and research endpoints return dictionaries rather than named response DTOs. Their shapes are implemented by their handlers/services, not enforced by a response model.
- FastAPI/Pydantic handle HTTP JSON serialization. There is no checked-in OpenAPI, protobuf, or GraphQL contract file.

## Communication Patterns

- Browser-to-backend calls and backend-to-provider requests are synchronous HTTP operations. The backend calls domain/service functions directly in-process; no internal REST service mesh or message broker is present.
- News ingestion can be triggered by `POST /api/v1/news/ingest` or an APScheduler job. When enabled, the scheduled job runs in the backend process at the configured interval, with its first run 30 seconds after startup and at most one scheduled instance at a time. A process-local lock also serializes scheduled/manual ingestion within that process; it is not a distributed lock.
- Eligible newly stored articles are committed before their FinBERT sentiment jobs are submitted to a bounded in-process thread pool (one worker, queue capacity 64). The scheduler also sweeps pending/stale processing records. Queue saturation leaves work pending for a later sweep; model-unavailable or inference-failed records require the explicit retry endpoint.
- Company pages combine database news with on-demand market, fundamentals, or model calls as appropriate. The prediction route loads adjusted daily history, finds linked stored articles, ranks a bounded set (optionally using Cohere), and invokes FinancialBERT Model v2.
- Voice uploads are synchronous: audio decoding and heuristic feature extraction run in the request, an optional transcript is passed to FinBERT, and the fused result is persisted before returning. Voice benchmark reads can seed canned examples for four tickers; do not treat these as user-submitted or independently evaluated audio.
- The strategy signal and backtest routes are synchronous service calls. The signal gate combines several current decision-support inputs. The historical backtest uses next-session open-to-open returns and simple trend/RSI/volatility rules, with optional dated FinBERT-news and voice vetoes; it does not replay the same FinancialBERT forecast gate as the live signal endpoint.
- Failures are surfaced as route errors or persisted job status. Cohere reranking logs its failure and falls back to deterministic local ranking. There is no general circuit breaker or automatic provider retry policy. Scheduled ingestion tries again on a later interval; sentiment's pending/stale sweep is a bounded requeue mechanism, not a provider retry loop.
- CORS allows configured browser origins; CORS is not authentication. No API authentication/authorization layer is implemented, and TLS termination is not configured in this application. Local examples use HTTP; a deployment must provide its own network access controls and TLS.

## Service Technology Matrix

| Service | Web | Data access | Discovery | Gateway | Health | Cache | Metrics |
|---|---|---|---|---|---|---|---|
| FinSight backend | FastAPI | SQLAlchemy; SQLite or PostgreSQL | None | None | `/health` | In-process/provider caches | No exporter found |
| FinSight frontend | Next.js | Backend HTTP API | None | None | None | Browser/Next fetch behavior | None found |
| PostgreSQL | N/A | PostgreSQL server | None | N/A | Compose `pg_isready` check | N/A | None configured here |

## Service Communication Sequence

<!-- mermaid-checked: every participant uses `participant Id as "Label"`, no \n in aliases/messages/notes, every alt/opt/loop closed by end, no `:` inside any alias -->
```mermaid
sequenceDiagram
    participant Scheduler as "APScheduler"
    participant Client as "Browser or API caller"
    participant API as "FastAPI routes"
    participant News as "News services"
    participant RSS as "Google News RSS"
    participant Relevance as "Relevance and Stocky models"
    participant Impact as "FinancialBERT Model v2"
    participant DB as "SQLAlchemy database"
    participant Queue as "Sentiment worker queue"
    participant FinBERT as "ProsusAI FinBERT"
    participant Ranking as "Company news reranker"
    participant Market as "Market data service"
    participant Yahoo as "Yahoo Finance"
    participant Voice as "Voice analysis service"
    participant Strategy as "Strategy signal service"

    Scheduler->>News: Run scheduled ingestion
    News->>RSS: Fetch configured feed
    RSS-->>News: RSS entries
    News->>Relevance: Score relevance and retrieve ticker candidates
    Relevance-->>News: Relevance and candidate evidence
    opt Candidate tickers available
        News->>Impact: Estimate issuer-conditioned article impact
        Impact-->>News: Regression output or unavailable status
    end
    News->>DB: Persist articles and ingestion state
    DB-->>News: Commit complete
    News-)Queue: Enqueue eligible article IDs
    Queue-)FinBERT: Classify stored article title
    FinBERT->>DB: Persist sentiment output or failure status
    Client->>API: GET /api/v1/companies/{ticker}/prediction
    API->>Market: Load adjusted daily history
    Market->>Yahoo: Request historical prices
    Yahoo-->>Market: Daily adjusted bars
    Market-->>API: Price history
    API->>DB: Read company-linked news
    DB-->>API: Candidate articles
    API->>Ranking: Rank company-linked article descriptions
    Ranking-->>API: Selected top-k descriptions
    API->>Impact: Predict expected return from selected context
    Impact-->>API: Expected-return output or unavailable status
    API-->>Client: History, selected news, and optional forecast point
    Client->>API: POST /api/v1/voice/upload
    API->>Voice: Analyze audio and optional transcript
    opt Transcript provided
        Voice->>FinBERT: Classify transcript polarity
        FinBERT-->>Voice: Text class scores
    end
    Voice->>DB: Persist fused voice analysis
    DB-->>Voice: Stored analysis
    Voice-->>API: Prosody, sentiment, and timeline
    API-->>Client: Voice analysis result
    Client->>API: GET /api/v1/strategy/signal/{ticker}
    API->>Strategy: Evaluate decision-support gates
    Strategy->>DB: Read dated news and voice records
    DB-->>Strategy: Available persisted signals
    Strategy-->>API: Decision and gate details
    API-->>Client: Decision-support result
```
