# backend/routes/upload.py
# Purpose: Handle video file upload and intake (Stage 1).
# Endpoints: POST /upload/

import hashlib
import os
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.db.models import Job, Upload
from backend.routes.auth import get_current_user
from backend.db.models import User

router = APIRouter(prefix="/upload", tags=["upload"])

BASE_DIR = Path(__file__).resolve().parents[2]
UPLOADS_DIR = BASE_DIR / "storage" / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


def _generate_video_id() -> str:
    """Generate a unique video_id of the form vid_{8hex}."""
    raw = f"{time.time_ns()}{os.getpid()}"
    return "vid_" + hashlib.sha256(raw.encode()).hexdigest()[:8]


@router.post("/")
async def upload_video(
    file: UploadFile = File(...),
    sport: str = Form(default=""),
    teams: str = Form(default=""),
    players: str = Form(default=""),
    event_keywords: str = Form(default=""),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Stage 1 — Intake.

    Accept a video file (multipart) plus metadata form fields.
    Generates a unique video_id, saves the file to storage/uploads/,
    writes rows to the uploads and jobs tables, and returns the new video_id.

    Parameters
    ----------
    file           : uploaded video file (.mp4 .mov .avi .mkv .webm)
    sport          : sport name (e.g. "cricket")
    teams          : comma-separated team names
    players        : comma-separated player names
    event_keywords : comma-separated event/tournament keywords
    current_user   : authenticated user (from Bearer token)

    Returns
    -------
    JSON: { video_id, filename, status }
    """
    # Validate extension
    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported file type '{suffix}'. Allowed: {ALLOWED_EXTENSIONS}",
        )

    video_id = _generate_video_id()
    safe_filename = f"{video_id}_{file.filename}"
    save_path = UPLOADS_DIR / safe_filename

    # Stream file to disk
    contents = await file.read()
    with open(save_path, "wb") as fh:
        fh.write(contents)

    # Persist Upload row
    upload = Upload(
        video_id=video_id,
        filename=file.filename,
        path=str(save_path),
        status="uploaded",
        sport=sport or None,
        teams=teams or None,
        players=players or None,
        event_keywords=event_keywords or None,
    )
    db.add(upload)

    # Persist Job row
    job = Job(
        video_id=video_id,
        user_id=current_user.id,
        status="uploaded",
    )
    db.add(job)

    db.commit()

    return {"video_id": video_id, "filename": file.filename, "status": "uploaded"}
