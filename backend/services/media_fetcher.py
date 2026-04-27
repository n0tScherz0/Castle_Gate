# backend/services/media_fetcher.py
# Purpose: Download validated candidate media files.
#          - URL pre-validated with HEAD request before any download attempt.
#          - No stub files — failed candidates are silently skipped.
#          - Only real downloaded files are returned in the results list.

import hashlib
import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parents[2]
CANDIDATES_DIR = BASE_DIR / "storage" / "candidates"
CANDIDATES_DIR.mkdir(parents=True, exist_ok=True)

DOWNLOAD_CAP = 20   # max candidates attempted per pipeline run
URL_TIMEOUT   = 10  # seconds for HEAD pre-validation
DL_TIMEOUT    = 120 # seconds for yt-dlp subprocess
HTTP_TIMEOUT  = 30  # seconds for direct HTTP stream

VIDEO_DOMAINS = {
    "v.redd.it", "youtube.com", "youtu.be", "streamable.com",
    "clips.twitch.tv", "twitter.com", "x.com", "medal.tv",
    "gfycat.com", "imgur.com", "i.imgur.com",
}

_DOWNLOAD_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _candidate_id() -> str:
    """Generate a unique candidate ID: candidate_{8hex}."""
    raw = f"{time.time_ns()}{os.getpid()}"
    return "candidate_" + hashlib.sha256(raw.encode()).hexdigest()[:8]


def _pre_validate_url(url: str) -> bool:
    """
    Perform a HEAD request to check the URL is reachable and returns 2xx.
    Falls back to a streaming GET (read 0 bytes) if HEAD is rejected.

    Returns True if the URL appears accessible, False otherwise.
    """
    if not url:
        return False
    try:
        resp = requests.head(
            url, headers=_DOWNLOAD_HEADERS, timeout=URL_TIMEOUT,
            allow_redirects=True,
        )
        if resp.status_code < 400:
            return True
        # Some servers reject HEAD — try GET with immediate close
        with requests.get(
            url, headers=_DOWNLOAD_HEADERS, stream=True, timeout=URL_TIMEOUT,
        ) as r:
            if r.status_code < 400:
                return True
        logger.warning("[downloader] URL unreachable (%d): %s — skipped", resp.status_code, url)
        return False
    except Exception as exc:
        logger.warning("[downloader] URL pre-validation failed: %s — %s — skipped", url, exc)
        return False


def _try_ytdlp(url: str, out_path: Path) -> bool:
    """
    Attempt to download via yt-dlp. Returns True if a real file was written.

    Parameters
    ----------
    url      : source URL to download
    out_path : destination path (yt-dlp may append extension)
    """
    try:
        cmd = [
            "yt-dlp",
            "--quiet",
            "--no-warnings",
            "--format", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "--output", str(out_path),
            "--merge-output-format", "mp4",
            "--no-playlist",
            "--socket-timeout", "30",
            "--add-header", f"User-Agent:{_DOWNLOAD_HEADERS['User-Agent']}",
            url,
        ]
        result = subprocess.run(cmd, timeout=DL_TIMEOUT, capture_output=True)
        if result.returncode == 0 and out_path.exists() and out_path.stat().st_size > 1024:
            return True
        # yt-dlp sometimes appends .mp4 automatically
        mp4 = Path(str(out_path) + ".mp4")
        if mp4.exists() and mp4.stat().st_size > 1024:
            mp4.rename(out_path)
            return True
        return False
    except Exception as exc:
        logger.debug("[downloader] yt-dlp failed for %s: %s", url, exc)
        return False


def _try_http_stream(url: str, out_path: Path) -> bool:
    """
    Attempt a direct HTTP GET stream download. Returns True if a non-empty
    video file was written.
    """
    try:
        with requests.get(
            url, stream=True, timeout=HTTP_TIMEOUT, headers=_DOWNLOAD_HEADERS,
        ) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")
            if "video" not in content_type and "octet-stream" not in content_type:
                return False
            with open(out_path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        fh.write(chunk)
        return out_path.exists() and out_path.stat().st_size > 1024
    except Exception as exc:
        logger.debug("[downloader] HTTP stream failed for %s: %s", url, exc)
        return False


# ── Main download function ────────────────────────────────────────────────────

def download_candidates(ranked_posts: list[dict], video_id: str) -> list[dict]:
    """
    Download up to DOWNLOAD_CAP ranked posts as local video files.

    Download strategy per post:
      0. URL pre-validation (HEAD request) — skip if unreachable.
      1. yt-dlp  — handles Reddit, YouTube, Streamable, Twitter, etc.
      2. Direct HTTP GET stream — for direct video URLs.
      3. If both fail — skip silently (no stub files).

    Only candidates with a successfully downloaded file are returned.

    Parameters
    ----------
    ranked_posts : output of candidate_ranker.rank_candidates()
    video_id     : parent upload video_id (for logging context)

    Returns
    -------
    list[dict] — one dict per successfully downloaded candidate, containing
                 all fields needed to persist a Candidate row.
    """
    results: list[dict] = []
    capped = ranked_posts[:DOWNLOAD_CAP]
    attempted = 0
    downloaded = 0

    for post in capped:
        attempted += 1
        cid = _candidate_id()
        media_url  = post.get("media_url") or ""
        reddit_url = post.get("reddit_url") or ""
        title      = post.get("title", "")
        subreddit  = post.get("subreddit", "")
        out_path   = CANDIDATES_DIR / f"{cid}.mp4"

        # Choose the URL to download: prefer resolved media_url, fall back to reddit_url
        download_url = media_url or reddit_url
        if not download_url:
            logger.warning("[%s] Candidate %s has no downloadable URL — skipped.", video_id, cid)
            continue

        # ── Step 0: URL pre-validation ────────────────────────────────────────
        if not _pre_validate_url(download_url):
            # Try reddit permalink as fallback source for yt-dlp
            if reddit_url and reddit_url != download_url and _pre_validate_url(reddit_url):
                download_url = reddit_url
            else:
                logger.warning("[%s] Skipping unreachable candidate: %s", video_id, download_url)
                continue

        local_path: Optional[str] = None

        # ── Step 1: yt-dlp ────────────────────────────────────────────────────
        if _try_ytdlp(download_url, out_path):
            local_path = str(out_path)
            logger.info("[%s] yt-dlp OK: %s → %s", video_id, download_url, out_path.name)

        # ── Step 2: HTTP stream ───────────────────────────────────────────────
        elif _try_http_stream(download_url, out_path):
            local_path = str(out_path)
            logger.info("[%s] HTTP stream OK: %s → %s", video_id, download_url, out_path.name)

        # ── Step 3: Both failed — skip ────────────────────────────────────────
        else:
            logger.warning(
                "[%s] All download methods failed for %s — candidate skipped.",
                video_id, download_url,
            )
            # Clean up any partial file
            if out_path.exists():
                out_path.unlink(missing_ok=True)
            continue

        downloaded += 1
        results.append(
            {
                "candidate_id":    cid,
                "title":           title,
                "source_url":      reddit_url,   # Reddit permalink
                "reddit_url":      reddit_url,
                "media_url":       media_url,
                "local_path":      local_path,
                "subreddit":       subreddit,
                "upvotes":         post.get("upvotes", 0),
                "created_utc":     post.get("created_utc", 0.0),
                "source_validated": post.get("source_validated", True),
                "relevance_score": post.get("relevance_score", 0.0),
            }
        )

    logger.info(
        "[%s] Download complete. attempted=%d downloaded=%d skipped=%d",
        video_id, attempted, downloaded, attempted - downloaded,
    )
    return results


# ── Legacy filter_posts kept for import compatibility ─────────────────────────
# The new pipeline does not call this — filtering is handled by post_validator
# and candidate_ranker. Retained only to avoid ImportError if anything imports it.

def filter_posts(posts, sport=None, teams=None, players=None, event=None):
    """
    Deprecated. No-op passthrough — returns posts unmodified.
    Filtering is now performed by post_validator and candidate_ranker.
    """
    return posts
