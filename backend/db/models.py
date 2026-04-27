# backend/db/models.py
# Purpose: SQLAlchemy ORM model definitions for all four database tables.

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from backend.db.database import Base


def _now() -> datetime:
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc)


# ── Users ────────────────────────────────────────────────────────────────────

class User(Base):
    """Registered user account."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(64), nullable=False)  # SHA-256 hex digest
    token = Column(String(64), nullable=True, index=True)  # plain session token
    created_at = Column(DateTime, default=_now)

    jobs = relationship("Job", back_populates="user", cascade="all, delete-orphan")


# ── Uploads ──────────────────────────────────────────────────────────────────

class Upload(Base):
    """Uploaded video file and associated metadata."""

    __tablename__ = "uploads"

    video_id = Column(String(16), primary_key=True)       # vid_{8hex}
    filename = Column(String(255), nullable=False)
    path = Column(Text, nullable=False)
    upload_time = Column(DateTime, default=_now)
    status = Column(String(32), default="uploaded")

    # Basic search metadata (kept for backward compat with history page)
    sport = Column(String(64), nullable=True)
    teams = Column(Text, nullable=True)          # comma-separated
    players = Column(Text, nullable=True)        # comma-separated
    event_keywords = Column(Text, nullable=True) # comma-separated

    # Full structured discovery constraints (JSON string)
    discovery_constraints = Column(Text, nullable=True)

    job = relationship("Job", back_populates="upload", uselist=False, cascade="all, delete-orphan")
    candidates = relationship("Candidate", back_populates="upload", cascade="all, delete-orphan")


# ── Candidates ───────────────────────────────────────────────────────────────

class Candidate(Base):
    """A single Reddit post / video candidate discovered for a given upload."""

    __tablename__ = "candidates"

    candidate_id = Column(String(24), primary_key=True)   # candidate_{8hex}
    video_id = Column(String(16), ForeignKey("uploads.video_id"), nullable=False)

    # Core fields
    title = Column(Text, nullable=False)
    source_url = Column(Text, nullable=False)       # Reddit permalink
    local_path = Column(Text, nullable=True)
    subreddit = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=_now)

    # Extended fields from real scraper
    reddit_url = Column(Text, nullable=True)        # https://reddit.com/...
    media_url = Column(Text, nullable=True)         # resolved media URL
    upvotes = Column(Integer, default=0)
    created_utc = Column(Float, nullable=True)      # Unix timestamp from Reddit
    source_validated = Column(Boolean, default=True)
    relevance_score = Column(Float, default=0.0)

    upload = relationship("Upload", back_populates="candidates")


# ── Jobs ─────────────────────────────────────────────────────────────────────

class Job(Base):
    """Pipeline job tracking all 6 stages for a given upload."""

    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(String(16), ForeignKey("uploads.video_id"), nullable=False, unique=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    status = Column(String(32), default="uploaded")
    queries_used = Column(Text, nullable=True)       # JSON string
    discovery_constraints = Column(Text, nullable=True)  # JSON string (mirrored from upload)
    total_scraped = Column(Integer, default=0)
    total_filtered = Column(Integer, default=0)
    total_downloaded = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)

    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    upload = relationship("Upload", back_populates="job")
    user = relationship("User", back_populates="jobs")
