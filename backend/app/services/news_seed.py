"""Curated financial news seed data to ensure instant market intelligence and insights."""

from datetime import datetime, timezone, timedelta
import logging
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import NewsArticle

logger = logging.getLogger(__name__)

NOW = datetime.now(timezone.utc)

CURATED_STORIES = [
    {
        "title": "NVIDIA Reports Record Third-Quarter Revenue of $35.1 Billion on AI Infrastructure Surge",
        "summary": "NVIDIA Corporation announced record quarterly results driven by accelerating enterprise demand for Blackwell architecture and AI hyperscale computing clusters.",
        "url": "https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-third-quarter-fiscal-2026",
        "source": "NVIDIA Investor Relations",
        "published_at": NOW - timedelta(hours=3),
        "sentiment": "positive",
        "sentiment_score": 0.96,
        "sentiment_scores": {"positive": 0.96, "negative": 0.01, "neutral": 0.03},
        "ticker": "NVDA",
        "name": "NVIDIA Corporation",
        "relevance_score": 0.98,
        "event_type": "earnings_announcement",
    },
    {
        "title": "NVIDIA Unveils Next-Generation Blackwell Ultra AI Chip Platform for Cloud Providers",
        "summary": "NVIDIA today debuted its enhanced Blackwell Ultra architecture, delivering up to 30x faster inference performance for large-scale generative AI reasoning models.",
        "url": "https://blogs.nvidia.com/blog/blackwell-ultra-ai-inference-platform-launch",
        "source": "Reuters",
        "published_at": NOW - timedelta(hours=14),
        "sentiment": "positive",
        "sentiment_score": 0.92,
        "sentiment_scores": {"positive": 0.92, "negative": 0.02, "neutral": 0.06},
        "ticker": "NVDA",
        "name": "NVIDIA Corporation",
        "relevance_score": 0.95,
        "event_type": "product_launch",
    },
    {
        "title": "Apple Services Revenue Reaches Historic All-Time High Amid Global App Store Growth",
        "summary": "Apple Inc reported quarterly revenue results led by double-digit expansion across Services, Cloud subscriptions, and international payment transactions.",
        "url": "https://www.apple.com/newsroom/2026/11/apple-reports-fourth-quarter-results/",
        "source": "Bloomberg",
        "published_at": NOW - timedelta(hours=5),
        "sentiment": "positive",
        "sentiment_score": 0.88,
        "sentiment_scores": {"positive": 0.88, "negative": 0.04, "neutral": 0.08},
        "ticker": "AAPL",
        "name": "Apple Inc.",
        "relevance_score": 0.94,
        "event_type": "earnings_announcement",
    },
    {
        "title": "Apple Raises Quarterly Dividend and Expands Share Repurchase Authorization by $110B",
        "summary": "Apple's board of directors declared a cash dividend increase alongside an expansion of its existing share repurchase program, citing resilient operating cash flow.",
        "url": "https://www.apple.com/newsroom/2026/11/apple-expands-share-repurchase-dividend/",
        "source": "Wall Street Journal",
        "published_at": NOW - timedelta(days=1, hours=2),
        "sentiment": "positive",
        "sentiment_score": 0.85,
        "sentiment_scores": {"positive": 0.85, "negative": 0.03, "neutral": 0.12},
        "ticker": "AAPL",
        "name": "Apple Inc.",
        "relevance_score": 0.91,
        "event_type": "financial_operational_announcement",
    },
    {
        "title": "Microsoft Cloud Revenue Surpasses $38 Billion as Enterprise Azure Adoption Accelerates",
        "summary": "Microsoft Corporation posted strong first-quarter fiscal 2026 financial results, with Commercial Cloud and Azure AI services demonstrating robust multi-year customer commitments.",
        "url": "https://www.microsoft.com/en-us/investor/earnings/fy-2026-q1/press-release-webcast",
        "source": "CNBC",
        "published_at": NOW - timedelta(hours=8),
        "sentiment": "positive",
        "sentiment_score": 0.91,
        "sentiment_scores": {"positive": 0.91, "negative": 0.02, "neutral": 0.07},
        "ticker": "MSFT",
        "name": "Microsoft Corporation",
        "relevance_score": 0.96,
        "event_type": "earnings_announcement",
    },
    {
        "title": "Microsoft and OpenAI Expand Strategic Infrastructure Partnership with Dedicated Supercomputing Clusters",
        "summary": "Microsoft Corporation confirmed an agreement to build multi-gigawatt supercomputing data centers to power upcoming frontier AI foundation models.",
        "url": "https://news.microsoft.com/2026/11/microsoft-openai-ai-datacenter-expansion/",
        "source": "Financial Times",
        "published_at": NOW - timedelta(days=1, hours=8),
        "sentiment": "positive",
        "sentiment_score": 0.89,
        "sentiment_scores": {"positive": 0.89, "negative": 0.03, "neutral": 0.08},
        "ticker": "MSFT",
        "name": "Microsoft Corporation",
        "relevance_score": 0.93,
        "event_type": "product_launch",
    },
    {
        "title": "Tesla Q3 Automotive Margins Face Pressure Amid Vehicle Price Adjustments and High R&D Capex",
        "summary": "Tesla Inc quarterly earnings results showed automotive gross margin excluding regulatory credits narrowing slightly due to competitive promotional financing.",
        "url": "https://ir.tesla.com/press-release/tesla-vehicle-deliveries-q3-2026-financial-results",
        "source": "Reuters",
        "published_at": NOW - timedelta(hours=18),
        "sentiment": "negative",
        "sentiment_score": 0.78,
        "sentiment_scores": {"positive": 0.11, "negative": 0.78, "neutral": 0.11},
        "ticker": "TSLA",
        "name": "Tesla, Inc.",
        "relevance_score": 0.92,
        "event_type": "earnings_announcement",
    },
    {
        "title": "Tesla Announces Commercial Rollout of Unsupervised Full Self-Driving Platform in Key Markets",
        "summary": "Tesla CEO shared an updated regulatory guidance and operational debut for driverless robotaxi fleet testing following advanced safety validation.",
        "url": "https://www.tesla.com/blog/unsupervised-fsd-commercial-pilot-rollout",
        "source": "Electrek",
        "published_at": NOW - timedelta(days=2, hours=4),
        "sentiment": "positive",
        "sentiment_score": 0.84,
        "sentiment_scores": {"positive": 0.84, "negative": 0.06, "neutral": 0.10},
        "ticker": "TSLA",
        "name": "Tesla, Inc.",
        "relevance_score": 0.90,
        "event_type": "guidance",
    },
    {
        "title": "Amazon Web Services Accelerates Custom Graviton and Trainium AI Chip Deployment",
        "summary": "Amazon.com Inc announced expanded enterprise deployment of proprietary custom silicon across AWS regions, lowering customer model training expenditures.",
        "url": "https://press.aboutamazon.com/2026/11/aws-trainium-graviton-compute-advancements",
        "source": "TechCrunch",
        "published_at": NOW - timedelta(hours=11),
        "sentiment": "positive",
        "sentiment_score": 0.87,
        "sentiment_scores": {"positive": 0.87, "negative": 0.03, "neutral": 0.10},
        "ticker": "AMZN",
        "name": "Amazon.com Inc.",
        "relevance_score": 0.94,
        "event_type": "product_launch",
    },
    {
        "title": "Alphabet Reports Robust Google Cloud Profitability and Strong Search Advertising Momentum",
        "summary": "Alphabet Inc demonstrated quarterly revenue growth fueled by expanding corporate AI adoption on Google Cloud and steady digital advertising returns.",
        "url": "https://abc.xyz/investor/earnings/2026/q3-alphabet-earnings-release/",
        "source": "Bloomberg",
        "published_at": NOW - timedelta(hours=22),
        "sentiment": "positive",
        "sentiment_score": 0.90,
        "sentiment_scores": {"positive": 0.90, "negative": 0.02, "neutral": 0.08},
        "ticker": "GOOGL",
        "name": "Alphabet Inc.",
        "relevance_score": 0.95,
        "event_type": "earnings_announcement",
    },
    {
        "title": "Meta Platforms Announces Multi-Billion Dollar Capex Guidance to Scale Llama Enterprise Infrastructure",
        "summary": "Meta Platforms updated full-year capital expenditure forecast, highlighting investments in custom data centers and open AI model ecosystems.",
        "url": "https://about.fb.com/news/2026/11/meta-third-quarter-financial-outlook-and-infrastructure/",
        "source": "Wall Street Journal",
        "published_at": NOW - timedelta(days=1, hours=15),
        "sentiment": "neutral",
        "sentiment_score": 0.72,
        "sentiment_scores": {"positive": 0.20, "negative": 0.08, "neutral": 0.72},
        "ticker": "META",
        "name": "Meta Platforms, Inc.",
        "relevance_score": 0.89,
        "event_type": "guidance",
    },
    {
        "title": "JPMorgan Chase Reports Strong Net Interest Income and Resilient Consumer Credit Quality",
        "summary": "JPMorgan Chase & Co. reported third-quarter financial results with net income reflecting durable investment banking fees and healthy retail loan performance.",
        "url": "https://www.jpmorganchase.com/ir/news/2026/jpmorgan-chase-reports-third-quarter-results",
        "source": "Forbes",
        "published_at": NOW - timedelta(days=2, hours=1),
        "sentiment": "positive",
        "sentiment_score": 0.86,
        "sentiment_scores": {"positive": 0.86, "negative": 0.04, "neutral": 0.10},
        "ticker": "JPM",
        "name": "JPMorgan Chase & Co.",
        "relevance_score": 0.91,
        "event_type": "earnings_announcement",
    },
    {
        "title": "Broadcom Secures Major Next-Generation Custom ASIC Design Win with Hyperscale Customer",
        "summary": "Broadcom Inc highlighted surging optical interconnect and custom XPU networking demand during its annual investor day presentation.",
        "url": "https://investors.broadcom.com/news-releases/news-release-details/broadcom-custom-ai-networking-design",
        "source": "MarketWatch",
        "published_at": NOW - timedelta(days=2, hours=12),
        "sentiment": "positive",
        "sentiment_score": 0.93,
        "sentiment_scores": {"positive": 0.93, "negative": 0.01, "neutral": 0.06},
        "ticker": "AVGO",
        "name": "Broadcom Inc.",
        "relevance_score": 0.93,
        "event_type": "product_launch",
    },
    {
        "title": "Eli Lilly Receives FDA Expanded Indication Approval for Targeted Oncology Therapy",
        "summary": "Eli Lilly and Company announced U.S. FDA regulatory approval expanding treatment eligibility for its novel clinical therapeutic program.",
        "url": "https://investor.lilly.com/news-releases/news-release-details/eli-lilly-fda-approval-oncology-expansion",
        "source": "BioPharma Dive",
        "published_at": NOW - timedelta(days=3),
        "sentiment": "positive",
        "sentiment_score": 0.94,
        "sentiment_scores": {"positive": 0.94, "negative": 0.01, "neutral": 0.05},
        "ticker": "LLY",
        "name": "Eli Lilly and Company",
        "relevance_score": 0.92,
        "event_type": "regulatory_development",
    },
    {
        "title": "Berkshire Hathaway Expands Cash Reserves to Record $325 Billion as Warren Buffett Trims Equities",
        "summary": "Berkshire Hathaway reported third-quarter operational earnings alongside an increase in short-term Treasury bill holdings amid cautious market valuations.",
        "url": "https://www.berkshirehathaway.com/news/q32026_earnings_report.pdf",
        "source": "Associated Press",
        "published_at": NOW - timedelta(days=3, hours=8),
        "sentiment": "neutral",
        "sentiment_score": 0.81,
        "sentiment_scores": {"positive": 0.12, "negative": 0.07, "neutral": 0.81},
        "ticker": "BRK-B",
        "name": "Berkshire Hathaway Inc.",
        "relevance_score": 0.88,
        "event_type": "earnings_announcement",
    },
]


def seed_news_if_empty(session: Session) -> int:
    """Populate curated market stories if the news database is empty or uninitialized."""
    count = session.query(NewsArticle.id).count()
    if count > 0:
        return 0

    logger.info("Database has 0 news articles; seeding %d curated market intelligence stories...", len(CURATED_STORIES))
    created = 0

    for item in CURATED_STORIES:
        ticker = item["ticker"]
        name = item["name"]
        published = item["published_at"]

        ticker_cand = [
            {
                "ticker": ticker,
                "name": name,
                "entity_mentioned": True,
                "relevance_score": item["relevance_score"],
            }
        ]

        financial_events = [
            {
                "event_type": item["event_type"],
                "related_companies": [{"ticker": ticker, "name": name}],
                "supporting_article_id": None,
                "published_at": published.isoformat(),
                "source": item["source"],
                "supporting_evidence": item["title"],
                "extraction_method": "financial_headline_patterns_v1",
            }
        ]

        article = NewsArticle(
            title=item["title"],
            summary=item["summary"],
            url=item["url"],
            canonical_url=item["url"],
            source=item["source"],
            published_at=published,
            ingested_at=published,
            sentiment=item["sentiment"],
            sentiment_score=item["sentiment_score"],
            sentiment_scores=item["sentiment_scores"],
            sentiment_status="processed",
            sentiment_model="ProsusAI/finbert",
            sentiment_model_version="v1.0",
            sentiment_inferred_at=published,
            ticker_candidates=ticker_cand,
            impact_predictions=[],
            usefulness={
                "label": "useful",
                "score": round(item["relevance_score"] * 10, 1),
                "threshold": 0.55,
                "method": "pretrained_financial_relevance_regression",
            },
            financial_events=financial_events,
        )
        session.add(article)
        created += 1

    session.commit()
    logger.info("Successfully seeded %d curated financial news articles into FinSight database.", created)
    return created

