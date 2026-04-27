# backend/routes/history.py
# Purpose: Return paginated job history for the authenticated user.
# Endpoints: GET /history

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.db.models import Candidate, Job, Upload, User
from backend.routes.auth import get_current_user

router = APIRouter(prefix="/history", tags=["history"])


@router.get("/")
def get_history(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return up to `limit` most recent jobs for the authenticated user.

    Each entry includes the upload metadata, job status, candidate count,
    and timestamps.  Jobs are ordered newest-first.

    Parameters
    ----------
    limit        : maximum number of jobs to return (1–100, default 20)
    current_user : authenticated user (from Bearer token)

    Returns
    -------
    JSON: { jobs: [ { video_id, filename, sport, status, candidates_found,
                      total_scraped, total_filtered, total_downloaded,
                      upload_time, updated_at } ] }
    """
    jobs = (
        db.query(Job)
        .filter(Job.user_id == current_user.id)
        .order_by(Job.created_at.desc())
        .limit(limit)
        .all()
    )

    results = []
    for job in jobs:
        upload: Upload = (
            db.query(Upload).filter(Upload.video_id == job.video_id).first()
        )
        candidate_count = (
            db.query(Candidate).filter(Candidate.video_id == job.video_id).count()
        )
        results.append(
            {
                "video_id": job.video_id,
                "filename": upload.filename if upload else "unknown",
                "sport": upload.sport if upload else None,
                "teams": upload.teams if upload else None,
                "status": job.status,
                "candidates_found": candidate_count,
                "total_scraped": job.total_scraped,
                "total_filtered": job.total_filtered,
                "total_downloaded": job.total_downloaded,
                "upload_time": upload.upload_time.isoformat() if upload and upload.upload_time else None,
                "updated_at": job.updated_at.isoformat() if job.updated_at else None,
            }
        )

    return {"jobs": results}
