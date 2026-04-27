# backend/services/reddit_scraper.py
# Purpose: Multi-stage Reddit retrieval engine.
#   - Strategy 1: PRAW (if credentials configured in .env)
#   - Strategy 2: Reddit public JSON API (no credentials required, always real data)
# Both strategies apply post_validator rules and return the same dict format.
# NO mock data. NO synthetic fallbacks. Empty list only if Reddit is truly unreachable.

import logging
import os
import time
from typing import Optional
from urllib.parse import urlencode

import requests as http_requests
from dotenv import load_dotenv

from backend.services.post_validator import (
    VIDEO_DOMAINS,
    MEDIA_HINTS,
    _is_video_domain,
    _is_reddit_comment_link,
)

load_dotenv()

logger = logging.getLogger(__name__)

# ── Sport → subreddit map ────────────────────────────────────────────────────
SPORT_SUBREDDIT_MAP: dict[str, list[str]] = {
    "cricket":    ["cricket", "IndianCricket", "IPL"],
    "soccer":     ["soccer", "football", "PremierLeague", "LaLiga", "ChampionsLeague"],
    "football":   ["nfl", "cfb"],
    "basketball": ["nba", "nbahighlights"],
    "baseball":   ["baseball", "mlb"],
    "hockey":     ["hockey", "nhl"],
    "tennis":     ["tennis"],
    "formula1":   ["formula1", "f1"],
    "mma":        ["mma", "ufc"],
    "boxing":     ["Boxing"],
    "rugby":      ["rugbyunion", "rugbyleague"],
    "golf":       ["golf"],
}
DEFAULT_SUBREDDITS = ["sports"]

VALID_SORT_MODES = {"relevance", "new", "top", "hot"}

_HTTP_HEADERS = {
    "User-Agent": "AntiGravity/1.0 (sports content discovery; contact via reddit)",
    "Accept": "application/json",
}
_HTTP_TIMEOUT = 15  # seconds per request


# ── Helpers ───────────────────────────────────────────────────────────────────

def _select_subreddits(constraints: dict) -> list[str]:
    preferred = constraints.get("preferred_subreddits") or []
    if isinstance(preferred, list) and any(s.strip() for s in preferred):
        return [s.strip() for s in preferred if s.strip()]
    sport = (constraints.get("sport") or "").lower().strip()
    return SPORT_SUBREDDIT_MAP.get(sport, DEFAULT_SUBREDDITS)


def _resolve_media_url_from_dict(post_data: dict) -> Optional[str]:
    """Extract best media URL from a Reddit JSON API post dict."""
    # Reddit-hosted video
    try:
        media = post_data.get("media") or post_data.get("secure_media") or {}
        rv = media.get("reddit_video", {})
        fallback = rv.get("fallback_url")
        if fallback:
            return fallback.split("?")[0]
    except Exception:
        pass
    # URL override
    override = post_data.get("url_overridden_by_dest")
    if override:
        return override
    return post_data.get("url")


def _validate_post_dict(post_data: dict, constraints: dict) -> Optional[dict]:
    """
    Apply the same validation rules as post_validator.extract_and_validate()
    but operating on a plain dict (from the HTTP JSON API).
    Returns a validated result dict or None if rejected.
    """
    post_id  = post_data.get("id", "")
    title    = post_data.get("title", "")
    url      = post_data.get("url", "") or ""
    is_video = post_data.get("is_video", False)
    post_hint= post_data.get("post_hint")
    is_self  = post_data.get("is_self", False)
    score    = post_data.get("score", 0) or 0

    # Reject text posts
    if is_self:
        return None
    # Reject empty / comment-page URLs
    if not url or _is_reddit_comment_link(url):
        return None
    # Min upvotes
    min_upvotes = constraints.get("min_upvotes", 0) or 0
    if score < min_upvotes:
        return None
    # Media signal check
    has_media = is_video or post_hint in MEDIA_HINTS or _is_video_domain(url)
    if not has_media:
        return None

    # Crosspost resolution
    crosspost_of = None
    try:
        cplist = post_data.get("crosspost_parent_list") or []
        if cplist:
            crosspost_of = cplist[0].get("id")
    except Exception:
        pass

    media_url  = _resolve_media_url_from_dict(post_data)
    permalink  = f"https://www.reddit.com{post_data.get('permalink', '')}"
    subreddit  = post_data.get("subreddit", "")
    created_utc= float(post_data.get("created_utc", 0))

    return {
        "id":             post_id,
        "title":          title,
        "reddit_url":     permalink,
        "media_url":      media_url,
        "subreddit":      subreddit,
        "score":          score,
        "created_utc":    created_utc,
        "upvotes":        score,
        "is_video":       is_video,
        "post_hint":      post_hint,
        "crosspost_of":   crosspost_of,
        "source_validated": True,
        "relevance_score":  0.0,
    }


# ── Strategy 1: PRAW ─────────────────────────────────────────────────────────

def _build_praw_client():
    """Return a PRAW Reddit instance or None if credentials are missing/broken."""
    try:
        import praw
        client_id     = os.getenv("REDDIT_CLIENT_ID", "")
        client_secret = os.getenv("REDDIT_CLIENT_SECRET", "")
        user_agent    = os.getenv("REDDIT_USER_AGENT", "AntiGravity/1.0")
        if not client_id or not client_secret or client_id == "your_client_id_here":
            return None
        reddit = praw.Reddit(
            client_id=client_id,
            client_secret=client_secret,
            user_agent=user_agent,
        )
        reddit.read_only = True
        _ = reddit.subreddit("sports").id
        return reddit
    except Exception as exc:
        logger.warning("[scraper] PRAW init failed: %s", exc)
        return None


def _scrape_via_praw(
    reddit, queries: list[str], subreddits: list[str],
    sort_mode: str, include_crossposts: bool, constraints: dict,
) -> list[dict]:
    """Search Reddit using PRAW and return validated post dicts."""
    from backend.services.post_validator import extract_and_validate

    seen_ids: set[str] = set()
    seen_content: set[str] = set()
    results: list[dict] = []

    for query in queries:
        for sub_name in subreddits:
            try:
                sub = reddit.subreddit(sub_name)
                raw = list(sub.search(query, sort=sort_mode, limit=25))
                valid_count = 0
                for post in raw:
                    pid = getattr(post, "id", None)
                    if not pid or pid in seen_ids:
                        continue
                    if not include_crossposts:
                        cplist = getattr(post, "crosspost_parent_list", None)
                        if cplist:
                            parent_id = cplist[0].get("id", "")
                            if parent_id in seen_content:
                                continue
                            seen_content.add(parent_id)
                    validated = extract_and_validate(post, constraints)
                    if validated:
                        seen_ids.add(pid)
                        results.append(validated)
                        valid_count += 1
                logger.info("[scraper/praw] q=%r sub=r/%s → %d raw %d valid",
                            query, sub_name, len(raw), valid_count)
            except Exception as exc:
                logger.warning("[scraper/praw] r/%s q=%r failed: %s", sub_name, query, exc)
    return results


# ── Strategy 2: Public Reddit JSON API (no credentials) ──────────────────────

def _scrape_via_http(
    queries: list[str], subreddits: list[str],
    sort_mode: str, include_crossposts: bool, constraints: dict,
) -> list[dict]:
    """
    Search Reddit via the public JSON API — requires no API credentials.
    URL: https://www.reddit.com/r/{sub}/search.json?q=...&sort=...&limit=25
    """
    seen_ids: set[str] = set()
    seen_content: set[str] = set()
    results: list[dict] = []

    session = http_requests.Session()
    session.headers.update(_HTTP_HEADERS)

    for query in queries:
        for sub_name in subreddits:
            try:
                params = {
                    "q":           query,
                    "sort":        sort_mode if sort_mode in ("relevance", "new", "top", "hot") else "relevance",
                    "limit":       25,
                    "restrict_sr": "true",
                    "type":        "link",
                    "t":           "all",
                }
                url = f"https://www.reddit.com/r/{sub_name}/search.json?{urlencode(params)}"
                resp = session.get(url, timeout=_HTTP_TIMEOUT)

                if resp.status_code == 429:
                    logger.warning("[scraper/http] Rate limited on r/%s — sleeping 5s", sub_name)
                    time.sleep(5)
                    resp = session.get(url, timeout=_HTTP_TIMEOUT)

                if resp.status_code != 200:
                    logger.warning("[scraper/http] r/%s returned HTTP %d", sub_name, resp.status_code)
                    continue

                data = resp.json()
                posts = data.get("data", {}).get("children", [])
                valid_count = 0

                for item in posts:
                    post_data = item.get("data", {})
                    pid = post_data.get("id")
                    if not pid or pid in seen_ids:
                        continue

                    if not include_crossposts:
                        cplist = post_data.get("crosspost_parent_list") or []
                        if cplist:
                            parent_id = cplist[0].get("id", "")
                            if parent_id in seen_content:
                                continue
                            seen_content.add(parent_id)

                    validated = _validate_post_dict(post_data, constraints)
                    if validated:
                        seen_ids.add(pid)
                        results.append(validated)
                        valid_count += 1

                logger.info("[scraper/http] q=%r sub=r/%s → %d raw %d valid",
                            query, sub_name, len(posts), valid_count)

                # Be polite — small delay between requests
                time.sleep(0.5)

            except Exception as exc:
                logger.warning("[scraper/http] r/%s q=%r failed: %s", sub_name, query, exc)
                continue

    return results


# ── Public entry point ────────────────────────────────────────────────────────

def scrape_reddit(queries: list[str], constraints: dict) -> list[dict]:
    """
    Search Reddit and return validated media-bearing post dicts.

    Tries PRAW first (if credentials are configured), then falls back
    to the public Reddit JSON API automatically — no credentials needed
    for the fallback. Both return real posts; neither uses mock data.

    Returns [] only if Reddit is genuinely unreachable or no media posts exist.
    """
    if not queries:
        logger.warning("[scraper] No queries provided — returning [].")
        return []

    target_subs  = _select_subreddits(constraints)
    sort_mode    = constraints.get("search_mode") or "relevance"
    if sort_mode not in VALID_SORT_MODES:
        sort_mode = "relevance"
    include_crossposts = constraints.get("include_crossposts", True)

    # ── Try PRAW first ────────────────────────────────────────────────────────
    reddit = _build_praw_client()
    if reddit:
        logger.info("[scraper] Using PRAW with %d subreddits.", len(target_subs))
        results = _scrape_via_praw(reddit, queries, target_subs, sort_mode, include_crossposts, constraints)
        logger.info("[scraper] PRAW complete. total_valid=%d", len(results))
        return results

    # ── Fallback: Public HTTP JSON API ────────────────────────────────────────
    logger.info(
        "[scraper] PRAW unavailable (no credentials). "
        "Falling back to Reddit public JSON API — real data, no auth required."
    )
    results = _scrape_via_http(queries, target_subs, sort_mode, include_crossposts, constraints)
    logger.info("[scraper] HTTP API complete. total_valid=%d", len(results))
    return results
