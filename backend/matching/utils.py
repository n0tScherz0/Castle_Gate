# backend/matching/utils.py
# Purpose: Caching, logging helpers, and shared utilities for the matching engine.

import hashlib
import logging
import os
import pickle
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

# ── Cache directory ──────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).resolve().parents[2]  # project root
CACHE_DIR = BASE_DIR / "storage" / "embedding_cache"
FRAME_PREVIEW_DIR = BASE_DIR / "static" / "frame_previews"


def ensure_dirs() -> None:
    """Create required directories if they don't exist."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    FRAME_PREVIEW_DIR.mkdir(parents=True, exist_ok=True)


def _cache_key(video_path: str) -> str:
    """
    Generate a deterministic cache key from the video file path + mtime.
    This ensures the cache is invalidated if the file changes.
    """
    try:
        mtime = os.path.getmtime(video_path)
    except OSError:
        mtime = 0.0
    raw = f"{os.path.abspath(video_path)}:{mtime}"
    return hashlib.sha256(raw.encode()).hexdigest()


def load_cached_embeddings(video_path: str) -> Optional[dict]:
    """
    Load cached embeddings for a video from disk.
    Returns a dict with 'embeddings' (np.ndarray) and 'timestamps' (list[float])
    or None if not cached.
    """
    ensure_dirs()
    key = _cache_key(video_path)
    cache_file = CACHE_DIR / f"{key}.pkl"
    if cache_file.exists():
        try:
            with open(cache_file, "rb") as f:
                data = pickle.load(f)
            logger.debug("Cache hit for %s (key=%s)", video_path, key[:12])
            return data
        except Exception as e:
            logger.warning("Cache read failed for %s: %s", video_path, e)
    return None


def save_cached_embeddings(
    video_path: str,
    embeddings: np.ndarray,
    timestamps: list,
) -> None:
    """Save embeddings and timestamps to disk cache."""
    ensure_dirs()
    key = _cache_key(video_path)
    cache_file = CACHE_DIR / f"{key}.pkl"
    try:
        with open(cache_file, "wb") as f:
            pickle.dump({"embeddings": embeddings, "timestamps": timestamps}, f)
        logger.debug("Cached embeddings for %s (key=%s)", video_path, key[:12])
    except Exception as e:
        logger.warning("Cache write failed for %s: %s", video_path, e)


def get_video_metadata(video_path: str) -> dict:
    """
    Extract basic video metadata (duration, resolution) using OpenCV.
    Returns dict with 'duration', 'width', 'height' or empty values on failure.
    """
    import cv2

    meta = {"duration": None, "width": None, "height": None}
    try:
        cap = cv2.VideoCapture(video_path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            meta["width"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            meta["height"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            if fps > 0 and frame_count > 0:
                meta["duration"] = frame_count / fps
            cap.release()
    except Exception as e:
        logger.debug("Metadata extraction failed for %s: %s", video_path, e)
    return meta
