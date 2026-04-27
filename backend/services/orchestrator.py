# backend/services/orchestrator.py
# Purpose: Execute the 6-stage pipeline in a daemon thread per job.

import json
import logging
import threading
from datetime import datetime, timezone
from typing import Callable

from backend.db.database import SessionLocal
from backend.db.models import Candidate, Job, Upload
from backend.services.keyword_generator import generate_queries
from backend.services.media_fetcher import download_candidates, filter_posts
from backend.services.reddit_scraper import scrape_reddit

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
      2  generating_queries → keyword generation
      3  scraping           → Reddit search
      4  filtering          → post filtering
      5  downloading        → media fetch
      6  completed / completed_mock / failed

    Parameters
    ----------
    video_id : the vid_{8hex} string for this job
    """
    db = SessionLocal()
    try:
        job: Job = db.query(Job).filter(Job.video_id == video_id).first()
        upload: Upload = db.query(Upload).filter(Upload.video_id == video_id).first()

        if not job or not upload:
            logger.error("Job/Upload not found for video_id=%s", video_id)
            return

        # ── Stage 2: Keyword Generation ───────────────────────────────────
        _set_status(db, job, "generating_queries")
        queries = generate_queries(
            sport=upload.sport,
            teams=upload.teams,
            players=upload.players,
            event=upload.event_keywords,
        )
        job.queries_used = json.dumps(queries)
        db.commit()

        # ── Stage 3: Reddit Scraping ──────────────────────────────────────
        _set_status(db, job, "scraping")
        posts, is_mock = scrape_reddit(queries)
        job.total_scraped = len(posts)
        db.commit()

        # ── Stage 4: Filtering ────────────────────────────────────────────
        _set_status(db, job, "filtering")
        filtered = filter_posts(
            posts,
            sport=upload.sport,
            teams=upload.teams,
            players=upload.players,
            event=upload.event_keywords,
        )
        job.total_filtered = len(filtered)
        db.commit()

        # ── Stage 5: Download ─────────────────────────────────────────────
        _set_status(db, job, "downloading")
        candidate_records = download_candidates(filtered, video_id)
        job.total_downloaded = len(candidate_records)
        db.commit()

        # Persist Candidate rows
        for rec in candidate_records:
            candidate = Candidate(
                candidate_id=rec["candidate_id"],
                video_id=video_id,
                title=rec["title"],
                source_url=rec["source_url"],
                local_path=rec["local_path"],
                subreddit=rec["subreddit"],
            )
            db.add(candidate)
        db.commit()

        # ── Stage 6: Complete ─────────────────────────────────────────────
        final_status = "completed_mock" if is_mock else "completed"
        _set_status(db, job, final_status)
        upload.status = final_status
        db.commit()
        logger.info("[%s] Pipeline complete. status=%s", video_id, final_status)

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
