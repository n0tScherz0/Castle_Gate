# backend/routes/discovery.py
# Purpose: Pipeline trigger, status polling, and results retrieval.
# Endpoints: POST /discover  GET /status/{video_id}  GET /results/{video_id}

import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.db.models import Candidate, Job, Upload, User
from backend.routes.auth import get_current_user
from backend.services.orchestrator import run_pipeline

router = APIRouter(tags=["discovery"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class DiscoverRequest(BaseModel):
    """Request body for POST /discover — full structured discovery constraints."""
    video_id: str

    # Core sport/event identifiers
    sport: Optional[str] = None
    league: Optional[str] = None
    team1: Optional[str] = None
    team2: Optional[str] = None
    players: Optional[str] = None          # comma-separated player names

    # Event specifics
    event_type: Optional[str] = None       # e.g. "century", "goal", "knockout"
    event_minute: Optional[str] = None     # e.g. "88", "over 47", "Q4"
    scoreline: Optional[str] = None        # e.g. "2-1", "103-98"

    # Temporal filters
    match_date: Optional[str] = None       # ISO date YYYY-MM-DD
    approx_time: Optional[str] = None      # e.g. "21:30 UTC"
    search_window_days: int = Field(default=7, ge=1, le=30)

    # Search behaviour
    search_mode: str = Field(default="relevance")
    max_results: int = Field(default=20, ge=5, le=50)
    min_upvotes: int = Field(default=0, ge=0)
    include_crossposts: bool = True
    only_media_posts: bool = True

    # Content hints
    approx_clip_duration: Optional[str] = None
    viral_expected: bool = False
    preferred_subreddits: List[str] = Field(default_factory=list)


# ── Helpers ───────────────────────────────────────────────────────────────────

STAGE_ORDER = [
    "uploaded",
    "generating_queries",
    "scraping",
    "filtering",
    "downloading",
    "completed",
]

TERMINAL_STATUSES = {"completed", "failed"}


def _stage_index(status_str: str) -> int:
    """Return the 0-based index of the current stage (for progress bars)."""
    try:
        return STAGE_ORDER.index(status_str)
    except ValueError:
        return len(STAGE_ORDER) - 1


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

    Accepts the full structured discovery constraints, persists them to the
    Upload and Job rows, then spawns the pipeline in a daemon thread.
    Returns immediately with the current (initial) status.

    Parameters
    ----------
    payload      : JSON body with video_id + all discovery constraints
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

    # ── Serialize the full constraints payload ─────────────────────────────────
    constraints_dict = payload.model_dump(exclude={"video_id"})
    constraints_json = json.dumps(constraints_dict)

    # ── Update Upload with constraints + backward-compat fields ───────────────
    upload.discovery_constraints = constraints_json
    upload.sport = payload.sport or upload.sport
    # teams = team1 + team2 for history page compatibility
    teams_parts = [t for t in [payload.team1, payload.team2] if t]
    if teams_parts:
        upload.teams = ", ".join(teams_parts)
    if payload.players:
        upload.players = payload.players
    # event_keywords = league + event_type for history compat
    event_parts = [t for t in [payload.league, payload.event_type] if t]
    if event_parts:
        upload.event_keywords = " ".join(event_parts)

    # ── Reset job counters for a clean run ────────────────────────────────────
    job.status = "uploaded"
    job.discovery_constraints = constraints_json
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

    Designed for polling by the frontend every few seconds.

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

    Parameters
    ----------
    video_id     : the vid_{8hex} identifier
    current_user : authenticated user

    Returns
    -------
    JSON with video_id, queries_used, candidates (with all extended fields),
    metadata counters, and status.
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
            "title":            c.title,
            "source_url":       c.source_url,
            "reddit_url":       c.reddit_url,
            "media_url":        c.media_url,
            "local_path":       c.local_path,
            "subreddit":        c.subreddit,
            "upvotes":          c.upvotes,
            "created_utc":      c.created_utc,
            "source_validated": c.source_validated,
            "relevance_score":  c.relevance_score,
        }
        for c in candidates_raw
    ]

    result = {
        "video_id": video_id,
        "queries_used": queries_used,
        "candidates": candidates,
        "metadata": {
            "total_scraped":  job.total_scraped,
            "filtered":       job.total_filtered,
            "downloaded":     job.total_downloaded,
        },
        "status": job.status,
    }

    if job.status == "failed" and job.error_message:
        result["error"] = job.error_message

    return result
