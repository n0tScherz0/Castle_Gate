# backend/services/keyword_generator.py
# Purpose: Generate 5–10 unique Reddit search query strings from video metadata.

import re
from itertools import product
from typing import Optional


_ACTION_NOUNS = [
    "century", "goal", "touchdown", "wicket", "hat trick", "slam dunk",
    "knockout", "home run", "ace", "birdie", "grand slam", "penalty",
    "free kick", "three pointer", "highlight", "clip", "moment",
]

_HIGHLIGHT_WORDS = ["highlight", "clip", "moments", "best", "top plays"]


def _clean(text: str) -> str:
    """Strip special characters and collapse whitespace."""
    return re.sub(r"[^a-zA-Z0-9 ]", " ", text).strip()


def _tokenise(text: str) -> list[str]:
    """Split cleaned text into tokens of length ≥ 3."""
    return [t for t in _clean(text).split() if len(t) >= 3]


def _to_tokens(value: Optional[str]) -> list[str]:
    """Convert a nullable comma-separated string to a token list."""
    if not value:
        return []
    return _tokenise(value.replace(",", " "))


def _dedup(queries: list[str]) -> list[str]:
    """Remove exact and near-duplicate queries (lowercased comparison)."""
    seen: set[str] = set()
    result: list[str] = []
    for q in queries:
        key = " ".join(sorted(q.lower().split()))
        if key not in seen:
            seen.add(key)
            result.append(q)
    return result


def generate_queries(
    sport: Optional[str],
    teams: Optional[str],
    players: Optional[str],
    event: Optional[str],
) -> list[str]:
    """
    Generate 5–10 unique search query strings (2–6 words each) from metadata.

    Rules applied:
      - At least 1 query: player + action noun
      - At least 1 query: sport + "highlight" or sport + "clip"
      - Combinations: sport+team, player+event, sport+event, team+event
      - No special characters; 2–6 words per query
      - Prefer specific over generic; deduplicated

    Parameters
    ----------
    sport   : sport name (e.g. "cricket")
    teams   : comma-separated team names
    players : comma-separated player names
    event   : event/tournament name (e.g. "IPL 2024")

    Returns
    -------
    list[str]  — between 5 and 10 unique query strings
    """
    sport_tokens = _tokenise(sport) if sport else []
    team_tokens = _to_tokens(teams)
    player_tokens = _to_tokens(players)
    event_tokens = _to_tokens(event)

    sport_str = " ".join(sport_tokens[:2]) if sport_tokens else ""
    team_str = " ".join(team_tokens[:2]) if team_tokens else ""
    player_str = " ".join(player_tokens[:3]) if player_tokens else ""
    event_str = " ".join(event_tokens[:3]) if event_tokens else ""

    queries: list[str] = []

    # ── Mandatory: sport + highlight/clip ────────────────────────────────────
    if sport_str:
        queries.append(f"{sport_str} highlight")
        queries.append(f"{sport_str} clip")

    # ── Mandatory: player + action noun ──────────────────────────────────────
    if player_str:
        for noun in _ACTION_NOUNS[:3]:
            queries.append(f"{player_str} {noun}")

    # ── Combinations ─────────────────────────────────────────────────────────
    parts = {
        "sport": sport_str,
        "team": team_str,
        "player": player_str,
        "event": event_str,
    }

    combo_pairs = [
        ("sport", "team"),
        ("player", "event"),
        ("sport", "event"),
        ("team", "event"),
        ("sport", "player"),
    ]
    for a, b in combo_pairs:
        va, vb = parts[a], parts[b]
        if va and vb:
            combined = f"{va} {vb}"
            word_count = len(combined.split())
            if 2 <= word_count <= 6:
                queries.append(combined)

    # ── Fallback generics ────────────────────────────────────────────────────
    if len(queries) < 5:
        for hw in _HIGHLIGHT_WORDS:
            if sport_str:
                queries.append(f"{sport_str} {hw}")
            if team_str:
                queries.append(f"{team_str} {hw}")
            if len(queries) >= 10:
                break

    # ── Final clean-up ───────────────────────────────────────────────────────
    queries = [q.strip() for q in queries if 2 <= len(q.split()) <= 6]
    queries = _dedup(queries)

    # Ensure at least 5, cap at 10
    if len(queries) < 5:
        fallbacks = [
            "sports highlights 2024",
            f"{sport_str} best moments" if sport_str else "sports best moments",
            f"{team_str} top plays" if team_str else "top sports plays",
            f"{player_str} amazing" if player_str else "amazing sports moments",
            "viral sports clip",
        ]
        for fb in fallbacks:
            queries.append(fb)
            if len(queries) >= 5:
                break
        queries = _dedup(queries)

    return queries[:10]
