# backend/routes/discovery.py
# Purpose: Pipeline trigger, status polling, and results retrieval.
# Endpoints: POST /discover  GET /status/{video_id}  GET /results/{video_id}

import json

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.db.models import Candidate, Job, Upload, User
from backend.routes.auth import get_current_user
from backend.services.orchestrator import run_pipeline

router = APIRouter(tags=["discovery"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class DiscoverRequest(BaseModel):
    """Request body for POST /discover."""
    video_id: str


# ── Helpers ──────────────────────────────────────────────────────────────────

STAGE_ORDER = [
    "uploaded",
    "generating_queries",
    "scraping",
    "filtering",
    "downloading",
    "completed",
]

TERMINAL_STATUSES = {"completed", "completed_mock", "failed"}


def _stage_index(status_str: str) -> int:
    """Return the 0-based index of the current stage (for progress bars)."""
    try:
        return STAGE_ORDER.index(status_str)
    except ValueError:
        return len(STAGE_ORDER) - 1  # treat unknown as complete


def _assert_ownership(job: Job, user: User) -> None:
    """Raise HTTP 403 if the job does not belong to the requesting user."""
    if job.user_id and job.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This job belongs to a different user.",
        )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/discover")
def start_discovery(
    payload: DiscoverRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Trigger the 6-stage discovery pipeline for a previously uploaded video.

    Validates that the video_id exists and belongs to the requesting user,
    then spawns the pipeline in a daemon thread.  Returns immediately with
    the current (initial) status.

    Parameters
    ----------
    payload      : JSON body with { video_id }
    current_user : authenticated user

    Returns
    -------
    JSON: { video_id, status, message }
    """
    video_id = payload.video_id

    upload = db.query(Upload).filter(Upload.video_id == video_id).first()
    if not upload:
        raise HTTPException(status_code=404, detail=f"video_id '{video_id}' not found.")

    job = db.query(Job).filter(Job.video_id == video_id).first()
    if not job:
        raise HTTPException(status_code=404, detail=f"No job record for '{video_id}'.")

    _assert_ownership(job, current_user)

    if job.status not in ("uploaded", "failed"):
        return {
            "video_id": video_id,
            "status": job.status,
            "message": "Pipeline already running or completed.",
        }

    # Reset counters so a re-run starts clean
    job.status = "uploaded"
    job.total_scraped = 0
    job.total_filtered = 0
    job.total_downloaded = 0
    job.error_message = None
    db.commit()

    run_pipeline(video_id)

    return {
        "video_id": video_id,
        "status": "uploaded",
        "message": "Pipeline started. Poll /status/{video_id} for updates.",
    }


@router.get("/status/{video_id}")
def get_status(
    video_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return the current pipeline status and stage counts for a job.

    Designed for polling by the frontend every 2 seconds.

    Parameters
    ----------
    video_id     : the vid_{8hex} identifier
    current_user : authenticated user

    Returns
    -------
    JSON: { video_id, status, stage_index, total_stages, total_scraped,
            total_filtered, total_downloaded, error }
    """
    job = db.query(Job).filter(Job.video_id == video_id).first()
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{video_id}' not found.")

    _assert_ownership(job, current_user)

    return {
        "video_id": video_id,
        "status": job.status,
        "stage_index": _stage_index(job.status),
        "total_stages": len(STAGE_ORDER),
        "total_scraped": job.total_scraped,
        "total_filtered": job.total_filtered,
        "total_downloaded": job.total_downloaded,
        "error": job.error_message,
    }


@router.get("/results/{video_id}")
def get_results(
    video_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return the final structured JSON result for a completed job.

    Schema matches Section 5 of the spec exactly.  If the job has not
    yet completed, returns its current status with empty candidates.

    Parameters
    ----------
    video_id     : the vid_{8hex} identifier
    current_user : authenticated user

    Returns
    -------
    JSON matching the Section 5 schema (see spec).
    """
    job = db.query(Job).filter(Job.video_id == video_id).first()
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{video_id}' not found.")

    _assert_ownership(job, current_user)

    queries_used: list[str] = []
    if job.queries_used:
        try:
            queries_used = json.loads(job.queries_used)
        except json.JSONDecodeError:
            queries_used = []

    candidates_raw = (
        db.query(Candidate).filter(Candidate.video_id == video_id).all()
    )
    candidates = [
        {
            "title": c.title,
            "source_url": c.source_url,
            "local_path": c.local_path,
            "subreddit": c.subreddit,
        }
        for c in candidates_raw
    ]

    result = {
        "video_id": video_id,
        "queries_used": queries_used,
        "candidates": candidates,
        "metadata": {
            "total_scraped": job.total_scraped,
            "filtered": job.total_filtered,
            "downloaded": job.total_downloaded,
        },
        "status": job.status,
    }

    if job.status == "failed" and job.error_message:
        result["error"] = job.error_message

    return result
