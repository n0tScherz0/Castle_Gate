# backend/services/keyword_generator.py
# Purpose: Generate targeted Reddit search queries from structured discovery
#          constraints. No generic fallbacks — every query must contain at least
#          one user-supplied token.

import re
from datetime import datetime
from typing import Optional


def _clean(text: str) -> str:
    """Strip special characters and collapse whitespace."""
    return re.sub(r"[^a-zA-Z0-9 ]", " ", text).strip()


def _tokenise(text: Optional[str]) -> list[str]:
    """Split cleaned text into tokens of length ≥ 3."""
    if not text:
        return []
    return [t for t in _clean(text).split() if len(t) >= 3]


def _join(*parts: Optional[str]) -> str:
    """Join non-empty parts into a single query string."""
    return " ".join(p for p in parts if p and p.strip())


def _dedup(queries: list[str]) -> list[str]:
    """Remove exact and near-duplicate queries (lowercased, order-insensitive)."""
    seen: set[str] = set()
    result: list[str] = []
    for q in queries:
        key = " ".join(sorted(q.lower().split()))
        if key not in seen and len(q.strip()) >= 3:
            seen.add(key)
            result.append(q)
    return result


def _fmt_date(date_str: Optional[str]) -> str:
    """
    Convert an ISO date string (YYYY-MM-DD) to a human-readable month+year string.
    Returns empty string on failure.
    """
    if not date_str:
        return ""
    try:
        dt = datetime.fromisoformat(str(date_str))
        return dt.strftime("%B %Y")  # e.g. "April 2024"
    except Exception:
        return ""


def generate_queries(constraints: dict) -> list[str]:
    """
    Generate a rich, deduplicated set of targeted Reddit search queries.

    Rules:
    - Every query must contain at least one user-supplied token.
    - No generic fallbacks ("sports highlights 2024", "viral clip", etc.).
    - Returns at most 15 queries.
    - Returns at most 3 queries if only sport is provided and nothing else.

    Parameters
    ----------
    constraints : full structured discovery payload dict

    Returns
    -------
    list[str] — between 1 and 15 unique query strings
    """
    sport    = (constraints.get("sport") or "").strip()
    league   = (constraints.get("league") or "").strip()
    team1    = (constraints.get("team1") or "").strip()
    team2    = (constraints.get("team2") or "").strip()
    players  = (constraints.get("players") or "").strip()
    ev_type  = (constraints.get("event_type") or "").strip()
    ev_min   = (constraints.get("event_minute") or "").strip()
    scorelin = (constraints.get("scoreline") or "").strip()
    match_dt = _fmt_date(constraints.get("match_date"))

    # Build token lists
    sport_tok   = " ".join(_tokenise(sport)[:2])
    league_tok  = " ".join(_tokenise(league)[:3])
    team1_tok   = " ".join(_tokenise(team1)[:2])
    team2_tok   = " ".join(_tokenise(team2)[:2])
    # For players, use the first full name (up to 3 tokens) as the primary query token,
    # and each individual name separately for combinatory queries.
    player_list: list[str] = []
    if players:
        for name in players.split(","):
            toks = _tokenise(name.strip())
            if toks:
                player_list.append(" ".join(toks[:3]))
    primary_player = player_list[0] if player_list else ""

    queries: list[str] = []

    # ── Primary (highest specificity): player + event_type + league ───────────
    if primary_player and ev_type and league_tok:
        queries.append(_join(primary_player, ev_type, league_tok))
    if primary_player and ev_type and team1_tok:
        queries.append(_join(primary_player, ev_type, team1_tok))

    # ── Player + scoreline ────────────────────────────────────────────────────
    if primary_player and scorelin:
        queries.append(_join(primary_player, scorelin))

    # ── Player + league + date ────────────────────────────────────────────────
    if primary_player and league_tok and match_dt:
        queries.append(_join(primary_player, league_tok, match_dt))

    # ── Player + event_minute ─────────────────────────────────────────────────
    if primary_player and ev_min:
        queries.append(_join(primary_player, ev_min))

    # ── Player + clip/highlight ───────────────────────────────────────────────
    if primary_player and ev_type:
        queries.append(_join(primary_player, ev_type, "clip"))
        queries.append(_join(primary_player, ev_type, "highlight"))
    elif primary_player:
        queries.append(_join(primary_player, "highlight"))
        queries.append(_join(primary_player, "clip"))

    # ── Additional players (secondary) ───────────────────────────────────────
    for player in player_list[1:3]:  # up to 2 more
        if ev_type:
            queries.append(_join(player, ev_type))
        else:
            queries.append(_join(player, "highlight"))

    # ── Team + event + league ─────────────────────────────────────────────────
    if team1_tok and team2_tok and league_tok:
        queries.append(_join(team1_tok, team2_tok, league_tok))
    if team1_tok and team2_tok and ev_type:
        queries.append(_join(team1_tok, team2_tok, ev_type))
    if team1_tok and team2_tok and match_dt:
        queries.append(_join(team1_tok, team2_tok, match_dt))

    # ── Team + league + date ──────────────────────────────────────────────────
    if team1_tok and league_tok and match_dt:
        queries.append(_join(team1_tok, league_tok, match_dt))

    # ── Sport + temporal ──────────────────────────────────────────────────────
    if sport_tok and match_dt and ev_type:
        queries.append(_join(sport_tok, match_dt, ev_type))
    if sport_tok and match_dt and league_tok:
        queries.append(_join(sport_tok, match_dt, league_tok))

    # ── Sport + event_type + clip ─────────────────────────────────────────────
    if sport_tok and ev_type:
        queries.append(_join(sport_tok, ev_type, "clip"))

    # ── League + event_type ───────────────────────────────────────────────────
    if league_tok and ev_type:
        queries.append(_join(league_tok, ev_type))
    if league_tok and ev_type and match_dt:
        queries.append(_join(league_tok, ev_type, match_dt))

    # ── Scoreline + teams ─────────────────────────────────────────────────────
    if scorelin and team1_tok and team2_tok:
        queries.append(_join(team1_tok, team2_tok, scorelin))

    # ── If only sport was given (sparse constraints) ──────────────────────────
    # Allow up to 3 sport-specific clip queries but nothing generic.
    if sport_tok and not any([league_tok, team1_tok, primary_player, ev_type]):
        queries.append(_join(sport_tok, "highlight"))
        queries.append(_join(sport_tok, "clip"))
        queries.append(_join(sport_tok, "video"))

    # ── Dedup and cap ────────────────────────────────────────────────────────
    queries = _dedup(queries)

    # Enforce sparse-constraint cap
    has_rich_constraints = any([league_tok, team1_tok, primary_player, ev_type, scorelin])
    if not has_rich_constraints:
        queries = queries[:3]
    else:
        queries = queries[:15]

    return queries
