#!/usr/bin/env python
"""Log the Szponciciel research metrics described in the report.

Every section below is emitted to the console (human-readable) and appended as
one structured JSON line per section to ``runs/logs/metrics.jsonl``:

- per-post metrics: raw views/engagement plus the normalized components and S_p
- category and topic aggregates: S_k and S_t
- under-explored categories and recent winners
- candidate article research score breakdown: S_k, P_t, D_t, R, B_e, S_a

Usage:

    # Inspect the real database (no-op / warnings until historical data exists).
    uv run python scripts/log_metrics.py

    # Demonstrate every metric on the documented worked examples (no history needed).
    uv run python scripts/log_metrics.py --demo

The DB refresh step (Zernio) runs only when ``ZERNIO_API_KEY`` is configured.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlmodel import Session

from config import settings
from db import get_engine, reset_db
from logging_config import get_logger, setup_logging
from models import Persona, PersonaRun, Run, RunMetrics
from nodes.researcher_node.scoring import _jaccard, _tokens, compute_research_score
from services.research_analytics_service import ResearchAnalyticsService

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _compact(value: Any) -> str:
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _emit(section: str, payload: dict[str, Any]) -> None:
    """Append one structured JSON line to metrics.jsonl and print it readably."""

    line = {"timestamp": _utcnow(), "section": section, **payload}
    settings.metrics_log_file.parent.mkdir(parents=True, exist_ok=True)
    with settings.metrics_log_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
    rendered = " ".join(f"{key}={_compact(value)}" for key, value in payload.items())
    print(f"[{section}] {rendered}")


def _log_posts(service: "ResearchAnalyticsService") -> None:
    posts = service.summarize_posts(days=14)
    if not posts:
        _emit(
            "posts",
            {
                "count": 0,
                "note": (
                    "No historical RunMetrics in the last 14 days. Metrics accumulate as posts are "
                    "published and refreshed. Run with --demo to see the documented worked examples."
                ),
            },
        )
        return

    _emit("posts", {"count": len(posts)})
    for post in posts:
        _emit(
            "post_metrics",
            {
                "topic": post["topic"],
                "category": post["category"],
                "title": post["title"],
                "views": post["views"],
                "engagement_rate": post["engagement_rate"],
                "views_per_hour": post["views_per_hour"],
                "shares_per_view": post["shares_per_view"],
                "saves_per_view": post["saves_per_view"],
                "norm_views_per_hour": _round4(post.get("views_per_hour_norm")),
                "norm_engagement_rate": _round4(post.get("engagement_rate_norm")),
                "norm_shares_per_view": _round4(post.get("shares_per_view_norm")),
                "norm_saves_per_view": _round4(post.get("saves_per_view_norm")),
                "S_p": post["score"],
            },
        )


def _round4(value: Any) -> Any:
    return round(value, 4) if isinstance(value, (int, float)) else value


def _log_summary(service: "ResearchAnalyticsService") -> None:
    summary = service.summarize(days=14)
    for category in summary["top_categories"]:
        _emit(
            "category_Sk",
            {
                "category": category["name"],
                "videos": category["videos"],
                "S_k": category["score"],
                "avg_views_per_hour": category["avg_views_per_hour"],
                "avg_engagement_rate": category["avg_engagement_rate"],
            },
        )
    for topic in summary["top_topics"]:
        _emit(
            "topic_St",
            {
                "topic": topic["name"],
                "videos": topic["videos"],
                "S_t": topic["score"],
                "avg_views_per_hour": topic["avg_views_per_hour"],
                "avg_engagement_rate": topic["avg_engagement_rate"],
            },
        )
    _emit("underexplored_categories", {"categories": summary["underexplored_categories"]})
    for winner in summary["recent_winners"]:
        _emit(
            "recent_winner",
            {
                "topic": winner["topic"],
                "category": winner["category"],
                "title": winner["title"],
                "S_p": winner["score"],
                "views": winner["views"],
                "engagement_rate": winner["engagement_rate"],
            },
        )


def _seed_demo_posts(engine: Any) -> None:
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        persona = Persona(
            id="demo",
            tiktok_account_id="demo-account",
            language="en",
            style="demo",
            tone="neutral",
            is_active=True,
        )
        ai_run = Run(
            status="completed",
            topic="AI agents",
            news_category="ai",
            research_query="AI agents news",
            source_article_title="AI agents replace office tasks",
        )
        world_run = Run(
            status="completed",
            topic="World diplomacy",
            news_category="world",
            research_query="world diplomacy news",
            source_article_title="Leaders meet for talks",
        )
        session.add(persona)
        session.add(ai_run)
        session.add(world_run)
        session.commit()
        session.refresh(ai_run)
        session.refresh(world_run)

        ai_persona_run = PersonaRun(
            run_id=ai_run.id,
            persona_id=persona.id,
            status="completed",
            zernio_post_id="post-ai",
            completed_at=now,
        )
        world_persona_run = PersonaRun(
            run_id=world_run.id,
            persona_id=persona.id,
            status="completed",
            zernio_post_id="post-world",
            completed_at=now,
        )
        session.add(ai_persona_run)
        session.add(world_persona_run)
        session.commit()
        session.refresh(ai_persona_run)
        session.refresh(world_persona_run)

        session.add(
            RunMetrics(
                run_id=ai_run.id,
                persona_run_id=ai_persona_run.id,
                persona_id=persona.id,
                zernio_post_id="post-ai",
                fetched_at=now,
                views=1000,
                shares=100,
                saves=40,
                engagement_rate=0.2,
                post_age_hours=2,
            )
        )
        session.add(
            RunMetrics(
                run_id=world_run.id,
                persona_run_id=world_persona_run.id,
                persona_id=persona.id,
                zernio_post_id="post-world",
                fetched_at=now,
                views=100,
                shares=2,
                saves=1,
                engagement_rate=0.03,
                post_age_hours=10,
            )
        )
        session.commit()


def _log_candidate_scoring_demo() -> None:
    """Compute and log S_a on the documented worked example (no DB needed)."""

    analytics = {
        "top_categories": [
            {"name": "ai", "videos": 3, "score": 0.9, "avg_views_per_hour": 500.0, "avg_engagement_rate": 0.12}
        ],
        "top_topics": [
            {"name": "AI agents", "videos": 2, "score": 0.8, "avg_views_per_hour": 450.0, "avg_engagement_rate": 0.1}
        ],
        "underexplored_categories": ["world"],
        "recent_winners": [],
    }
    score = compute_research_score(
        topic="AI agents replace office tasks",
        category="ai",
        analytics=analytics,
        hook_strength=0.8,
        urgency=0.7,
        emotional_intensity=0.6,
        audience_breadth=0.9,
        search_kind="exploit",
    )

    topic_tokens = _tokens("AI agents replace office tasks")
    historical_tokens = _tokens("AI agents")
    _emit(
        "topic_similarity_demo",
        {
            "topic": "AI agents replace office tasks",
            "topic_tokens": sorted(topic_tokens),
            "historical_topic": "AI agents",
            "historical_topic_tokens": sorted(historical_tokens),
            "jaccard_J": _jaccard(topic_tokens, historical_tokens),
            "P_t": score["similar_topic_performance_score"],
        },
    )
    _emit(
        "candidate_research_score_demo",
        {
            "topic": "AI agents replace office tasks",
            "category": "ai",
            "search_kind": "exploit",
            "P": 0.8,
            "H": 0.7,
            "I_e": 0.6,
            "S_o": 0.9,
            "D_t": score["content_fit_score"],
            "S_k": score["category_performance_score"],
            "P_t": score["similar_topic_performance_score"],
            "R": score["recency_score"],
            "B_e": score["exploration_bonus"],
            "S_a": score["final_research_score"],
        },
    )


def _run_default(log: Any) -> int:
    service = ResearchAnalyticsService()

    refreshed = 0
    if settings.zernio_api_key:
        try:
            refreshed = len(service.refresh_from_zernio())
            log.info("metrics.refresh_completed", refreshed=refreshed)
        except Exception as exc:
            log.exception(
                "metrics.refresh_failed",
                error_type=exc.__class__.__name__,
                error_message=str(exc),
            )

    _emit(
        "snapshot_start",
        {
            "source": "database",
            "refresh_days": 7,
            "summary_days": 14,
            "refreshed_rows": refreshed,
        },
    )
    _log_posts(service)
    _log_summary(service)
    log.info("metrics.snapshot_done", file=str(settings.metrics_log_file))
    return 0


def _run_demo(log: Any) -> int:
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"

    reset_db()
    _seed_demo_posts(get_engine())
    service = ResearchAnalyticsService(engine=get_engine())

    _emit(
        "snapshot_start",
        {
            "source": "demo",
            "note": "Synthetic data replicating the documented worked examples; no historical data required.",
        },
    )
    _log_posts(service)
    _log_summary(service)
    _log_candidate_scoring_demo()
    log.info("metrics.snapshot_done", file=str(settings.metrics_log_file))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Log the documented worked examples on an in-memory database.",
    )
    args = parser.parse_args()

    if args.demo:
        os.environ["DATABASE_URL"] = "sqlite:///:memory:"

    setup_logging()
    log = get_logger("log_metrics")

    if args.demo:
        return _run_demo(log)
    return _run_default(log)


if __name__ == "__main__":
    raise SystemExit(main())
