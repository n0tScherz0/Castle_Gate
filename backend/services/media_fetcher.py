# backend/services/media_fetcher.py
# Purpose: Filter scraped posts and download candidate videos.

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

# ── Constants ────────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).resolve().parents[2]
CANDIDATES_DIR = BASE_DIR / "storage" / "candidates"
CANDIDATES_DIR.mkdir(parents=True, exist_ok=True)

DOWNLOAD_CAP = 20  # max candidates per pipeline run

VIDEO_DOMAINS = {
    "v.redd.it", "youtube.com", "youtu.be", "streamable.com",
    "clips.twitch.tv", "twitter.com", "x.com", "medal.tv", "gfycat.com",
}


# ── Filtering ────────────────────────────────────────────────────────────────

def _domain_matches(url: str) -> bool:
    """Return True if the URL's domain is in the known video-hosting list."""
    try:
        host = urlparse(url).netloc.lower()
        return any(host == d or host.endswith("." + d) for d in VIDEO_DOMAINS)
    except Exception:
        return False


def _title_matches(
    title: str,
    sport: Optional[str],
    teams: Optional[str],
    players: Optional[str],
    event: Optional[str],
) -> bool:
    """
    Return True if the post title contains at least one keyword token
    from the user-supplied metadata (case-insensitive, min token length 3).
    """
    lower_title = title.lower()
    sources = []
    for raw in [sport, teams, players, event]:
        if raw:
            sources.extend(raw.replace(",", " ").split())
    tokens = [t.lower() for t in sources if len(t) >= 3]
    return any(tok in lower_title for tok in tokens)


def filter_posts(
    posts: list[dict],
    sport: Optional[str],
    teams: Optional[str],
    players: Optional[str],
    event: Optional[str],
) -> list[dict]:
    """
    Apply the three-criteria filter from Stage 4 of the pipeline spec.

    A post is kept if ANY of:
      (a) Its URL matches a known video-hosting domain.
      (b) is_video == True.
      (c) Title contains at least one keyword token (≥ 3 chars).

    Parameters
    ----------
    posts  : list of raw post dicts from reddit_scraper
    sport, teams, players, event : user-supplied metadata strings

    Returns
    -------
    list[dict] — subset of posts that passed at least one criterion
    """
    filtered = []
    for post in posts:
        url = post.get("url", "")
        title = post.get("title", "")
        is_video = post.get("is_video", False)

        if (
            _domain_matches(url)
            or is_video
            or _title_matches(title, sport, teams, players, event)
        ):
            filtered.append(post)

    return filtered


# ── Download ─────────────────────────────────────────────────────────────────

def _candidate_id() -> str:
    """Generate a unique candidate ID: candidate_{8hex}."""
    return "candidate_" + hashlib.md5(str(time.time_ns()).encode()).hexdigest()[:8]


def _try_ytdlp(url: str, out_path: Path) -> bool:
    """
    Attempt to download a video using yt-dlp.

    Parameters
    ----------
    url      : source URL
    out_path : destination file path (without extension — yt-dlp adds it)

    Returns
    -------
    bool — True if download succeeded and a file now exists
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
            url,
        ]
        result = subprocess.run(cmd, timeout=120, capture_output=True)
        if result.returncode == 0 and out_path.exists():
            return True
        # yt-dlp may append .mp4 itself
        mp4 = Path(str(out_path) + ".mp4")
        if mp4.exists():
            mp4.rename(out_path)
            return True
        return False
    except Exception as exc:
        logger.debug("yt-dlp failed for %s: %s", url, exc)
        return False


def _try_http_stream(url: str, out_path: Path) -> bool:
    """
    Attempt a direct HTTP GET stream download for the given URL.

    Parameters
    ----------
    url      : direct media URL
    out_path : destination .mp4 file path

    Returns
    -------
    bool — True if a non-empty file was written
    """
    try:
        headers = {"User-Agent": "AntiGravity/1.0"}
        with requests.get(url, stream=True, timeout=30, headers=headers) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")
            if "video" not in content_type and "octet-stream" not in content_type:
                return False
            with open(out_path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    fh.write(chunk)
        return out_path.exists() and out_path.stat().st_size > 1024
    except Exception as exc:
        logger.debug("HTTP stream failed for %s: %s", url, exc)
        return False


def _write_stub(candidate_id: str, url: str) -> Path:
    """
    Write a stub text file when all download methods fail.

    Parameters
    ----------
    candidate_id : unique candidate identifier
    url          : original source URL

    Returns
    -------
    Path to the stub file
    """
    stub_path = CANDIDATES_DIR / f"{candidate_id}.stub.txt"
    stub_path.write_text(f"SOURCE_URL: {url}\nSTATUS: download_failed\n")
    return stub_path


def download_candidates(filtered_posts: list[dict], video_id: str) -> list[dict]:
    """
    Download up to DOWNLOAD_CAP filtered posts as local video files.

    Download strategy per post:
      1. yt-dlp  (handles Reddit, YouTube, Streamable, Twitter …)
      2. Direct HTTP GET stream
      3. Write stub .txt if both fail

    Parameters
    ----------
    filtered_posts : output of filter_posts()
    video_id       : parent upload video_id (for logging context)

    Returns
    -------
    list[dict] — one dict per candidate:
        candidate_id, title, source_url, local_path, subreddit
    """
    results = []
    capped = filtered_posts[:DOWNLOAD_CAP]

    for post in capped:
        cid = _candidate_id()
        url = post.get("url", "")
        permalink = post.get("permalink", url)
        title = post.get("title", "")
        subreddit = post.get("subreddit", "")
        out_path = CANDIDATES_DIR / f"{cid}.mp4"

        local_path: Optional[str] = None

        # Strategy 1 — yt-dlp
        if _try_ytdlp(url, out_path):
            local_path = str(out_path)
            logger.info("[%s] yt-dlp OK: %s", video_id, url)

        # Strategy 2 — HTTP stream
        elif _try_http_stream(url, out_path):
            local_path = str(out_path)
            logger.info("[%s] HTTP stream OK: %s", video_id, url)

        # Strategy 3 — stub
        else:
            stub = _write_stub(cid, url)
            local_path = str(stub)
            logger.warning("[%s] Both methods failed — stub written: %s", video_id, stub)

        results.append(
            {
                "candidate_id": cid,
                "title": title,
                "source_url": permalink,
                "local_path": local_path,
                "subreddit": subreddit,
            }
        )

    return results
