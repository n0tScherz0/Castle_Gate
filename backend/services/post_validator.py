# backend/services/post_validator.py
# Purpose: Validate and extract structured data from a PRAW Submission object.
#          Returns None if the post fails any rejection rule; otherwise returns
#          a clean dict ready for ranking and download.

import logging
from typing import Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# ── Video-hosting domains ─────────────────────────────────────────────────────
VIDEO_DOMAINS = {
    "v.redd.it",
    "youtube.com",
    "youtu.be",
    "streamable.com",
    "clips.twitch.tv",
    "twitter.com",
    "x.com",
    "medal.tv",
    "gfycat.com",
    "imgur.com",
    "i.imgur.com",
}

# Post hints that indicate real media content
MEDIA_HINTS = {"link", "rich:video", "hosted:video"}

# Reddit URL prefixes that signal comment pages, not media
_REDDIT_COMMENT_PREFIXES = (
    "https://www.reddit.com/r/",
    "https://reddit.com/r/",
)


def _is_video_domain(url: str) -> bool:
    """Return True if the URL's netloc is in the known video-hosting set."""
    try:
        netloc = urlparse(url).netloc.lower().lstrip("www.")
        return any(netloc == d or netloc.endswith("." + d) for d in VIDEO_DOMAINS)
    except Exception:
        return False


def _is_reddit_comment_link(url: str) -> bool:
    """Return True if the URL points to a Reddit post/comment page (not a media link)."""
    try:
        parsed = urlparse(url)
        if "reddit.com" not in parsed.netloc:
            return False
        # Media on Reddit is served from v.redd.it — anything under /r/.../comments/
        # is a discussion thread, not a direct media URL.
        return "/comments/" in parsed.path
    except Exception:
        return False


def _resolve_media_url(post) -> Optional[str]:
    """
    Resolve the best available direct media URL from a PRAW Submission.

    Priority:
      1. Reddit-hosted video: post.media['reddit_video']['fallback_url']
      2. URL override (crosspost destination): post.url_overridden_by_dest
      3. Fallback: post.url
    """
    # 1. Reddit native video
    try:
        if post.is_video and post.media:
            rv = post.media.get("reddit_video", {})
            fallback = rv.get("fallback_url")
            if fallback:
                return fallback.split("?")[0]  # strip query params
    except Exception:
        pass

    # 2. URL override (crosspost resolution)
    try:
        override = getattr(post, "url_overridden_by_dest", None)
        if override:
            return override
    except Exception:
        pass

    # 3. Direct URL
    try:
        return post.url
    except Exception:
        return None


def extract_and_validate(post, constraints: dict) -> Optional[dict]:
    """
    Validate a PRAW Submission and extract a structured dict.

    Parameters
    ----------
    post        : praw.models.Submission
    constraints : full discovery constraints dict from the request payload

    Returns
    -------
    dict   — if the post passes all checks
    None   — if the post fails any rejection rule
    """
    try:
        post_id = post.id
        title = post.title or ""
        url = post.url or ""
        is_video = getattr(post, "is_video", False)
        post_hint = getattr(post, "post_hint", None)
        is_self = getattr(post, "is_self", False)
        score = getattr(post, "score", 0)
    except Exception as exc:
        logger.debug("[validator] Failed to read post attributes: %s", exc)
        return None

    # ── Rejection rule 1: text-only self post ─────────────────────────────────
    if is_self:
        logger.debug("[validator] Rejected %s — is_self post", post_id)
        return None

    # ── Rejection rule 2: empty or comment-page URL ───────────────────────────
    if not url or _is_reddit_comment_link(url):
        logger.debug("[validator] Rejected %s — no media URL or comment link", post_id)
        return None

    # ── Rejection rule 3: minimum upvotes ─────────────────────────────────────
    min_upvotes = constraints.get("min_upvotes", 0) or 0
    if score < min_upvotes:
        logger.debug("[validator] Rejected %s — score %d < min_upvotes %d", post_id, score, min_upvotes)
        return None

    # ── Rejection rule 4: only_media_posts filter ────────────────────────────
    only_media = constraints.get("only_media_posts", True)
    if only_media:
        has_media = (
            is_video
            or post_hint in MEDIA_HINTS
            or _is_video_domain(url)
        )
        if not has_media:
            logger.debug("[validator] Rejected %s — no media signal (only_media_posts=True)", post_id)
            return None

    # ── Rejection rule 5: no useful media signal at all ──────────────────────
    # Even when only_media_posts=False, exclude posts with zero media signal
    # and no video-domain URL (catches news articles, wiki links, etc.)
    has_any_media = (
        is_video
        or post_hint in MEDIA_HINTS
        or _is_video_domain(url)
    )
    if not has_any_media:
        logger.debug("[validator] Rejected %s — no media signal at all", post_id)
        return None

    # ── Crosspost resolution ──────────────────────────────────────────────────
    crosspost_of = None
    try:
        cplist = getattr(post, "crosspost_parent_list", None)
        if cplist:
            crosspost_of = cplist[0].get("id")
    except Exception:
        pass

    # ── Media URL resolution ──────────────────────────────────────────────────
    media_url = _resolve_media_url(post)

    # ── Build output dict ─────────────────────────────────────────────────────
    try:
        permalink = f"https://www.reddit.com{post.permalink}"
        subreddit = str(post.subreddit)
        created_utc = float(post.created_utc)
    except Exception:
        permalink = url
        subreddit = ""
        created_utc = 0.0

    result = {
        "id": post_id,
        "title": title,
        "reddit_url": permalink,
        "media_url": media_url,
        "subreddit": subreddit,
        "score": score,
        "created_utc": created_utc,
        "upvotes": score,
        "is_video": is_video,
        "post_hint": post_hint,
        "crosspost_of": crosspost_of,
        "source_validated": True,
        "relevance_score": 0.0,
    }

    logger.debug("[validator] Accepted %s — %s (score=%d)", post_id, title[:60], score)
    return result
