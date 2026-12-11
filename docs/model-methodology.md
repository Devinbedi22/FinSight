# Sentiment and Forecasting Methodology

This note separates FinSight's live news models from its standalone forecasting research. The repository contains model integrations and evaluation procedures, but it does not establish that any model predicts returns reliably or produces a profitable strategy.

## Live news analysis: different models, different questions

FinSight uses several model stages. They are not interchangeable, and an output from one stage should not be read as another stage's result.

| Stage | Model or method | Input and output | Role and boundary |
|---|---|---|---|
| Financial relevance | `stocky-ai/fin-impact-xlmr` sequence-classification/regression model | Headline text; a configured, clamped/rescaled relevance score and a `useful`/`not_useful` label | Filters or prioritizes market-related stories. This is not a sentiment label or a forecast. |
| Ticker retrieval | Stocky (`stocky-ai/stock-predictor-scratch`) plus explicit issuer-alias matching | Headline and S&P 500 ticker universe; candidate tickers with retrieval/evidence metadata | Suggests company candidates. A match is not guaranteed entity resolution. If Stocky is unavailable, explicit issuer-name matches may remain; scores are not fabricated. |
| Article sentiment | `ProsusAI/finbert` | Stored article title; positive, neutral, and negative labels with class scores | Runs asynchronously for eligible stored articles. It is separate from relevance and return estimation. Status distinguishes unprocessed, processing, processed, unavailable-model, and inference-failed work. |
| Article impact | FinancialBERT Model v2 regression head | Company/security context, current headline, and up to the configured number of earlier linked headlines; scalar output bucketed around the configured neutral band | Produces a per-ticker model estimate. A reported-share-move rule can replace it when an explicitly named common stock/ADR headline reports a move; that override describes reported direction, not a future reaction. |
| Company point forecast | FinancialBERT Model v2 regression head | The descriptions of selected company-linked stored stories, reranked for the issuer; one scalar expected return | The prediction route multiplies the latest adjusted close by `1 + expected_return` to form one displayed 30-day forecast-price point. It does not produce a path or uncertainty interval. |
| Optional news reranking | Cohere rerank API, when configured; otherwise local ranking | Company-specific query and retrieved article descriptions; ordered top-k stories | Selects context for the company forecast. This is retrieval/ranking, not another return model. |

The sentiment worker is queued after eligible new stories have been persisted. It uses a single background worker and bounded queue so inference does not block the ingestion request. Queue saturation leaves eligible stories pending for a scheduled sweep; unavailable or failed inference can be retried through the article sentiment retry endpoint. A null sentiment is not a neutral classification: inspect the article's `sentiment_status`.

The article-impact endpoint and company-forecast endpoint use the same FinancialBERT v2 inference adapter but have different inputs and meanings. A per-article impact may be overridden by a reported move; the company page combines selected stored descriptions and returns an experimental expected-return point. Neither is a calibrated probability, causal estimate, or investment recommendation.

## Live forecast interpretation

The company prediction is assembled at request time from retrieved stored news and Yahoo Finance adjusted daily history. The `as_of` date identifies the last observed history point used to scale the predicted return; `horizon_days` is 30. A missing history, relevant news, or checkpoint can result in no prediction rather than a meaningful zero forecast.

This live route is not the price-only research pipeline below. It does not load that pipeline's Ridge, Random Forest, or HistGradientBoosting models, and its displayed output is not the result of those experiments.

## Voice prosody and optional text fusion

The voice-analysis path extracts acoustic features from uploaded WAV/PCM audio and maps them through hand-authored rules to heuristic confidence, stress, valence, arousal, and tone labels. It can optionally classify a supplied transcript with FinBERT and combine text polarity with the vocal valence; the default text weight is 0.55, configurable in application settings. The fusion also flags selected text-versus-tone divergences. These are rule-based indicators, not a trained acoustic emotion model or validated measures of an executive's confidence, intent, or future company performance.

Company voice history may be seeded with bundled benchmark records for selected tickers. A record returned by the history endpoint is therefore not, by itself, proof that it came from an uploaded recording or constitutes independently verified earnings-call evidence. Audio quality, speaker identity, language, recording conditions, and the heuristic assumptions can all affect the scores.

## Live decision-support signal and separate backtest

The `/strategy/signal/{ticker}` route combines a technical-regime/momentum assessment, polarity from processed company-linked FinBERT news, a FinancialBERT 30-day point estimate when news context is available, and the latest stored voice analysis. Rule-based score adjustments and hard vetoes produce `TRADE`, `WATCH`, or `ABSTAIN` plus a conviction score. These labels describe the application's decision-support rules; they are not calibrated probabilities, an executable order, or evidence of expected profitability.

The `/strategy/backtest/{ticker}` and `/strategy/portfolio-backtest` routes run a different, simpler historical simulation. They use technical trend, RSI, and realized-volatility rules, with optional dated FinBERT-news and voice-prosody vetoes; they do **not** replay the live signal's FinancialBERT forecast gate. At each decision date the rules use information through that bar's close, enter at the next observed open, and exit at the following open. The simulator compares with buy-and-hold and SPY, applies a configurable fee, and portfolio mode allocates equal slots across selected tickers on common sessions. This execution convention limits same-day look-ahead in the rule calculation, but it does not establish that the backtest is a deployable or profitable strategy.

## Separate price-only forecasting research

The `backend/app/research/forecasting.py` dataset builder and `forecasting_phase5c.py` model-selection code are research tools, not dependencies of the live company prediction route. The stages documented under `backend/evaluations/` describe their protocols:

- **Phase 5A** builds point-in-time rows from adjusted daily OHLCV and technical/benchmark/sector features. It targets 5- and 20-session returns, entering at the next observed session's adjusted open and exiting at the horizon session's adjusted close. It compares zero-return and training-period-mean baselines with Ridge regression and L2 logistic direction models. Its synthetic run checks mechanics only; synthetic metrics are not market evidence.
- **Phase 5B** describes manual acquisition, validation, and evaluation of a fixed five-stock Yahoo Finance snapshot, with SPY and mapped sector ETF proxies. The universe is a present-day fixed list, not historical S&P 500 membership.
- **Phase 5C** evaluates pooled Ridge, Random Forest, and HistGradientBoosting regression candidates and logistic/tree direction candidates. It selects configurations on chronological validation windows (2020–2023 and the pre-holdout portion of 2024) and reserves anchors from 2024-10-24 onward for a one-time final holdout. Preprocessing is fit on training rows; labels that cross split boundaries are purged.
- **Phases 5D and 5E** are forward-tracking and operations workflows. They keep predictions and later outcome assessments separate and append-only; they do not promote a research model into the live API.

For command details and the exact data checks for each stage, see [Phase 5A](../backend/evaluations/PHASE5A.md), [Phase 5B](../backend/evaluations/PHASE5B.md), [Phase 5C](../backend/evaluations/PHASE5C.md), [Phase 5D](../backend/evaluations/PHASE5D.md), [Phase 5E](../backend/evaluations/PHASE5E.md), and the [evaluation index](../backend/evaluations/README.md).

## Evaluation methodology and what it can establish

The research reports compare predictions with simple baselines on the same eligible out-of-sample dates. Regression metrics include MAE and RMSE; direction metrics include directional accuracy and balanced accuracy; Brier score is used for classifier outputs. The candidate-selection objective is validation MAE for regression and validation Brier score for classification. Classifier scores are uncalibrated and must not be interpreted as trustworthy probabilities.

The walk-forward and fixed chronological holdout designs reduce common sources of leakage: features use bars available by the anchor, preprocessing is learned from training data, and target labels that overlap split boundaries are purged. Phase 5B/5C paired moving-block bootstrap intervals retain some within-ticker serial dependence from overlapping targets. They are descriptive intervals, not significance tests. Overlapping forecast horizons still make observations dependent.

No performance result is asserted here. Repository evaluation scripts and protocols are not themselves evidence that a model beats a baseline; results must be generated from validated data, with their corresponding artifact and provenance, before any numerical claim is made.

The strategy backtest is a separate decision-support simulation, not one of the Phase 5A–5E forecasting experiments and not a validation of the live FinancialBERT signal. Its benchmark comparisons should be interpreted only with the exact input data, date coverage, fee assumptions, and returned run metadata; no backtest result is asserted in this document.

## Material limitations

- The FinBERT polarity classifier, financial-relevance model, and FinancialBERT return regressor have different training tasks. Repository integration does not independently validate their calibration, domain fit, or out-of-sample quality.
- The upstream FinancialBERT notebook uses a random split and selects epochs using test loss; it is not a strict out-of-time evaluation. The application does not reproduce the upstream retrieval system.
- Yahoo Finance adjusted history may be revised after corporate actions or provider corrections. Downloaded history is not a true historical data vintage, and quote data are not real time.
- Current S&P 500 constituents and the Phase 5B fixed ticker list do not provide point-in-time historical membership; survivorship and membership look-ahead remain concerns.
- Phase 5A–5C experiments exclude news sentiment and SEC fundamentals because their historical availability was not established for the datasets. Live news-linked inference does not make those features valid historical predictors.
- Adjusted-open-to-adjusted-close targets are measurement conventions, not verified fills. The evaluations do not include transaction costs, spreads, market impact, borrow constraints, or a complete executable trading strategy.
- Logistic and tree classifier outputs are uncalibrated. The live FinancialBERT scalar has no confidence interval, calibrated probability, or validated abstention policy.
- Voice confidence, stress, valence, and mismatch outputs are hand-built acoustic heuristics; they can be affected by recording and speaker conditions and are not validated psychological or financial labels. Bundled benchmark records may be seeded for selected tickers.
- The strategy simulator is distinct from live signal evaluation and from Phases 5A–5E. Dated local news and voice records, historical data revisions, simplified execution, and the configured fee model limit how strongly its output can support historical or prospective claims.
- `main.ipynb` and its static return/figure artifacts describe a separate legacy experiment, not the live API or Phases 5A–5E. The project audit documents a future-shift issue in that notebook's moving-average logic; its outputs should not be treated as leakage-safe validation.
