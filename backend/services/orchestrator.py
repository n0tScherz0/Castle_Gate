# backend/services/orchestrator.py
# Purpose: Execute the 6-stage pipeline in a daemon thread per job.
#          Uses the rewritten discovery service layer — no mock data.

import json
import logging
import threading
from datetime import datetime, timezone
from typing import Callable

from backend.db.database import SessionLocal
from backend.db.models import Candidate, Job, Upload
from backend.services.keyword_generator import generate_queries
from backend.services.media_fetcher import download_candidates
from backend.services.reddit_scraper import scrape_reddit
from backend.services.candidate_ranker import rank_candidates

logger = logging.getLogger(__name__)


def _now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


def _set_status(db, job: Job, status: str) -> None:
    """
    Persist a new status string to the job row and commit.

    Parameters
    ----------
    db     : SQLAlchemy session
    job    : Job ORM instance to update
    status : new status string (e.g. 'scraping', 'completed')
    """
    job.status = status
    job.updated_at = _now()
    db.commit()
    logger.info("[%s] Stage → %s", job.video_id, status)


def _run_pipeline(video_id: str) -> None:
    """
    Execute all 6 pipeline stages for the given video_id.

    Opens its own DB session (safe for thread use). Updates job.status
    after each stage transition. On any unhandled exception, sets
    status='failed' with a brief error_message.

    Stages:
      1  uploaded           → intake already done by /upload/
      2  generating_queries → keyword generation from structured constraints
      3  scraping           → Reddit search + post validation
      4  filtering          → ranking candidates by relevance
      5  downloading        → media fetch + URL pre-validation
      6  completed / failed

    Parameters
    ----------
    video_id : the vid_{8hex} string for this job
    """
    db = SessionLocal()
    try:
        job: Job = db.query(Job).filter(Job.video_id == video_id).first()
        upload: Upload = db.query(Upload).filter(Upload.video_id == video_id).first()

        if not job or not upload:
            logger.error("[%s] Job/Upload not found.", video_id)
            return

        # ── Load discovery constraints ─────────────────────────────────────────
        constraints: dict = {}
        if job.discovery_constraints:
            try:
                constraints = json.loads(job.discovery_constraints)
            except json.JSONDecodeError:
                logger.warning("[%s] Could not parse discovery_constraints JSON.", video_id)

        # Fall back to legacy upload fields if constraints are sparse
        if not constraints.get("sport") and upload.sport:
            constraints["sport"] = upload.sport
        if not constraints.get("players") and upload.players:
            constraints["players"] = upload.players
        if not constraints.get("league") and upload.event_keywords:
            constraints["league"] = upload.event_keywords

        # ── Stage 2: Keyword Generation ────────────────────────────────────────
        _set_status(db, job, "generating_queries")
        queries = generate_queries(constraints)
        logger.info("[%s] Generated %d queries: %s", video_id, len(queries), queries)
        job.queries_used = json.dumps(queries)
        db.commit()

        if not queries:
            logger.warning(
                "[%s] No queries generated from constraints — completing with 0 candidates.",
                video_id,
            )
            _set_status(db, job, "completed")
            upload.status = "completed"
            db.commit()
            return

        # ── Stage 3: Reddit Scraping ───────────────────────────────────────────
        _set_status(db, job, "scraping")
        valid_posts = scrape_reddit(queries, constraints)
        job.total_scraped = len(valid_posts)
        db.commit()
        logger.info("[%s] Scrape returned %d valid posts.", video_id, len(valid_posts))

        # ── Stage 4: Ranking / Filtering ──────────────────────────────────────
        _set_status(db, job, "filtering")
        ranked = rank_candidates(valid_posts, constraints)
        job.total_filtered = len(ranked)
        db.commit()
        logger.info("[%s] Ranked to %d candidates.", video_id, len(ranked))

        # ── Stage 5: Download ──────────────────────────────────────────────────
        _set_status(db, job, "downloading")
        candidate_records = download_candidates(ranked, video_id)
        job.total_downloaded = len(candidate_records)
        db.commit()

        # Persist Candidate rows
        for rec in candidate_records:
            candidate = Candidate(
                candidate_id     = rec["candidate_id"],
                video_id         = video_id,
                title            = rec["title"],
                source_url       = rec["source_url"],
                local_path       = rec["local_path"],
                subreddit        = rec["subreddit"],
                reddit_url       = rec.get("reddit_url"),
                media_url        = rec.get("media_url"),
                upvotes          = rec.get("upvotes", 0),
                created_utc      = rec.get("created_utc", 0.0),
                source_validated = rec.get("source_validated", True),
                relevance_score  = rec.get("relevance_score", 0.0),
            )
            db.add(candidate)
        db.commit()

        # ── Stage 6: Complete ──────────────────────────────────────────────────
        _set_status(db, job, "completed")
        upload.status = "completed"
        db.commit()
        logger.info(
            "[%s] Pipeline complete. scraped=%d ranked=%d downloaded=%d",
            video_id, job.total_scraped, job.total_filtered, job.total_downloaded,
        )

    except Exception as exc:  # noqa: BLE001
        logger.exception("[%s] Pipeline failed: %s", video_id, exc)
        try:
            job = db.query(Job).filter(Job.video_id == video_id).first()
            if job:
                job.status = "failed"
                job.error_message = str(exc)[:500]
                job.updated_at = _now()
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


def run_pipeline(video_id: str) -> threading.Thread:
    """
    Launch the 6-stage pipeline in a daemon thread and return it.

    The thread is marked daemon=True so it won't block process shutdown.

    Parameters
    ----------
    video_id : the vid_{8hex} string for this job

    Returns
    -------
    threading.Thread — the started thread (caller may join if desired)
    """
    thread = threading.Thread(
        target=_run_pipeline,
        args=(video_id,),
        name=f"pipeline-{video_id}",
        daemon=True,
    )
    thread.start()
    logger.info("[%s] Pipeline thread started.", video_id)
    return thread
