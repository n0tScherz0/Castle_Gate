# backend/services/candidate_ranker.py
# Purpose: Score and rank validated candidate posts using weighted relevance
#          signals. No random scores — all weights are deterministic.

import logging
import re
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

# ── Sport → primary subreddit lists (used for subreddit-match bonus) ──────────
SPORT_SUBREDDIT_MAP = {
    "cricket":    ["cricket", "indiancricket", "ipl"],
    "soccer":     ["soccer", "football", "premierleague", "laliga", "championsleague"],
    "football":   ["nfl", "cfb", "fantasyfootball"],
    "basketball": ["nba", "nbahighlights", "basketballhighlights"],
    "baseball":   ["baseball", "mlb"],
    "hockey":     ["hockey", "nhl"],
    "tennis":     ["tennis"],
    "formula1":   ["formula1", "f1"],
    "mma":        ["mma", "ufc"],
    "boxing":     ["boxing"],
    "rugby":      ["rugbyunion", "rugbyleague"],
    "golf":       ["golf"],
}


def _tokenise(text: Optional[str]) -> list[str]:
    """Return a list of lowercase word tokens (length ≥ 3) from text."""
    if not text:
        return []
    cleaned = re.sub(r"[^a-zA-Z0-9 ]", " ", text)
    return [t.lower() for t in cleaned.split() if len(t) >= 3]


def _token_match_count(title_tokens: list[str], source_tokens: list[str]) -> int:
    """Count how many source tokens appear in title_tokens."""
    title_set = set(title_tokens)
    return sum(1 for t in source_tokens if t in title_set)


def _score_candidate(post: dict, constraints: dict) -> float:
    """
    Compute a weighted relevance score for a single validated post dict.

    Parameters
    ----------
    post        : validated post dict from post_validator
    constraints : full discovery constraints dict

    Returns
    -------
    float — relevance score (higher = more relevant)
    """
    score = 0.0
    title_tokens = _tokenise(post.get("title", ""))
    subreddit = (post.get("subreddit") or "").lower()
    upvotes = post.get("upvotes", 0) or 0

    # ── Player name match (+25 per token) ────────────────────────────────────
    player_tokens = _tokenise(constraints.get("players"))
    player_hits = _token_match_count(title_tokens, player_tokens)
    score += player_hits * 25

    # ── Team name match (+20 per token) ──────────────────────────────────────
    team1_tokens = _tokenise(constraints.get("team1"))
    team2_tokens = _tokenise(constraints.get("team2"))
    score += _token_match_count(title_tokens, team1_tokens) * 20
    score += _token_match_count(title_tokens, team2_tokens) * 20

    # ── League/tournament match (+15 per token) ───────────────────────────────
    league_tokens = _tokenise(constraints.get("league"))
    score += _token_match_count(title_tokens, league_tokens) * 15

    # ── Event type match (+20 per token) ──────────────────────────────────────
    event_tokens = _tokenise(constraints.get("event_type"))
    score += _token_match_count(title_tokens, event_tokens) * 20

    # ── Sport match in title (+10) ────────────────────────────────────────────
    sport_tokens = _tokenise(constraints.get("sport"))
    if _token_match_count(title_tokens, sport_tokens) > 0:
        score += 10

    # ── Subreddit is in sport's primary list (+15) ────────────────────────────
    sport_key = (constraints.get("sport") or "").lower()
    primary_subs = SPORT_SUBREDDIT_MAP.get(sport_key, [])
    if subreddit in primary_subs:
        score += 15

    # ── Media quality signals ─────────────────────────────────────────────────
    if post.get("is_video"):
        score += 20
    hint = post.get("post_hint") or ""
    if hint in ("hosted:video", "rich:video"):
        score += 15
    if post.get("media_url"):
        score += 10
    if post.get("crosspost_of"):
        score += 10

    # ── Upvote tiers ─────────────────────────────────────────────────────────
    if upvotes >= 1000:
        score += 15
    elif upvotes >= 500:
        score += 10
    elif upvotes >= 100:
        score += 5

    # ── Viral expected boost (+10 if viral_expected and upvotes > 500) ────────
    if constraints.get("viral_expected") and upvotes >= 500:
        score += 10

    # ── Temporal proximity bonus (+20) ────────────────────────────────────────
    match_date_str = constraints.get("match_date")
    search_window = int(constraints.get("search_window_days") or 7)
    created_utc = post.get("created_utc") or 0.0
    if match_date_str and created_utc:
        try:
            match_dt = datetime.fromisoformat(str(match_date_str)).replace(tzinfo=timezone.utc)
            post_dt = datetime.fromtimestamp(created_utc, tz=timezone.utc)
            delta_days = abs((post_dt - match_dt).total_seconds()) / 86400
            if delta_days <= search_window:
                score += 20
        except Exception:
            pass

    # ── Scoreline match (+25) ────────────────────────────────────────────────
    scoreline = constraints.get("scoreline") or ""
    if scoreline:
        scoreline_tokens = _tokenise(scoreline)
        # Also check raw scoreline string (e.g. "2-1") directly in title
        title_raw = (post.get("title") or "").lower()
        if scoreline.lower() in title_raw or _token_match_count(title_tokens, scoreline_tokens) > 0:
            score += 25

    # ── Event minute/over/quarter in title (+15) ──────────────────────────────
    event_minute = constraints.get("event_minute") or ""
    if event_minute:
        if event_minute.lower() in (post.get("title") or "").lower():
            score += 15

    return score


def rank_candidates(posts: list[dict], constraints: dict) -> list[dict]:
    """
    Score all validated posts, sort descending by relevance, and slice.

    Parameters
    ----------
    posts       : list of validated post dicts from post_validator
    constraints : full discovery constraints dict

    Returns
    -------
    list[dict] — sorted and sliced, relevance_score filled in each dict
    """
    if not posts:
        return []

    for post in posts:
        post["relevance_score"] = _score_candidate(post, constraints)

    ranked = sorted(posts, key=lambda p: p["relevance_score"], reverse=True)

    max_results = int(constraints.get("max_results") or 20)
    max_results = max(1, min(max_results, 50))
    sliced = ranked[:max_results]

    top_score = sliced[0]["relevance_score"] if sliced else 0.0
    logger.info(
        "[ranker] Ranked %d candidates. Top score: %.1f. Returning top %d.",
        len(ranked), top_score, len(sliced),
    )

    return sliced
