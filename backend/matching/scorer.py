# backend/matching/scorer.py
# Purpose: Sub-score computation and final weighted aggregation.
# All scores are normalized to 0–100. No random or hardcoded values.

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np

from backend.matching.comparator import AlignmentResult

logger = logging.getLogger(__name__)


@dataclass
class SubScores:
    """All computed sub-scores for a source–candidate comparison."""
    visual_similarity: float = 0.0      # 0–100
    temporal_sequence: float = 0.0      # 0–100
    partial_overlap: float = 0.0        # 0–100
    edit_robustness: float = 0.0        # 0–100
    metadata_support: float = 50.0      # 0–100, defaults to neutral
    final_score: float = 0.0            # 0–100, weighted combination


# ── Weights ──────────────────────────────────────────────────────────────────
W_VISUAL = 0.40
W_TEMPORAL = 0.25
W_OVERLAP = 0.20
W_ROBUSTNESS = 0.10
W_METADATA = 0.05


def compute_visual_similarity(sim_matrix: np.ndarray) -> float:
    """
    Visual Similarity Score (0–100).

    Mean of the 90th-percentile cosine similarity values across the
    similarity matrix (suppresses noise from low-match frames).
    """
    if sim_matrix.size == 0:
        return 0.0

    # For each source frame, get its best match in the candidate
    best_per_source = np.max(sim_matrix, axis=1)

    if len(best_per_source) == 0:
        return 0.0

    # 90th percentile of these best-match values
    p90 = float(np.percentile(best_per_source, 90))

    # Also include the mean of top matches for stability
    top_mask = best_per_source >= np.percentile(best_per_source, 10)
    top_mean = float(np.mean(best_per_source[top_mask]))

    # Blend: 70% p90 + 30% top_mean for robustness
    raw = 0.7 * p90 + 0.3 * top_mean

    # Cosine similarity is in [-1, 1]; map to 0–100
    # Practically for visual embeddings, values are usually in [0, 1]
    score = float(np.clip(raw * 100.0, 0.0, 100.0))
    return round(score, 2)


def compute_temporal_sequence(
    sim_matrix: np.ndarray,
    alignment: AlignmentResult,
) -> float:
    """
    Temporal Sequence Score (0–100).

    Measures how well matched frame pairs preserve temporal ordering.
    Uses monotonic alignment ratio: what fraction of matched pairs
    maintain strictly increasing order in both source and candidate.
    """
    if sim_matrix.size == 0:
        return 0.0

    num_source, num_candidate = sim_matrix.shape

    # For each source frame (in order), find its best matching candidate frame
    best_candidate_indices = np.argmax(sim_matrix, axis=1)

    if len(best_candidate_indices) < 2:
        # With 0-1 frames, temporal ordering is trivially preserved
        return 100.0

    # Count monotonically increasing pairs
    monotonic_count = 0
    total_pairs = len(best_candidate_indices) - 1

    for i in range(total_pairs):
        if best_candidate_indices[i + 1] >= best_candidate_indices[i]:
            monotonic_count += 1

    # LCS-like ratio: fraction of pairs preserving order
    if total_pairs == 0:
        return 100.0

    ratio = monotonic_count / total_pairs
    score = float(np.clip(ratio * 100.0, 0.0, 100.0))
    return round(score, 2)


def compute_partial_overlap(
    alignment: AlignmentResult,
    source_duration: float,
    candidate_duration: float,
) -> float:
    """
    Partial Overlap Score (0–100).

    Ratio of best-matching candidate segment length to source video length.
    Penalized for very short overlaps, rewarded for meaningful coverage.
    """
    if source_duration <= 0 or candidate_duration <= 0:
        return 50.0  # Neutral if durations unknown

    overlap_ratio = alignment.overlap_ratio  # Fraction of source frames matched

    # Also consider the duration ratio
    duration_ratio = min(candidate_duration, source_duration) / max(candidate_duration, source_duration)

    # Blend: 60% overlap_ratio + 40% duration_ratio
    raw = 0.6 * overlap_ratio + 0.4 * duration_ratio

    score = float(np.clip(raw * 100.0, 0.0, 100.0))
    return round(score, 2)


def compute_edit_robustness(sim_matrix: np.ndarray) -> float:
    """
    Edit Robustness Score (0–100).

    Based on the distribution of similarity scores across matched frames.
    Low variance = consistent match (robust to edits) → high score.
    High variance = inconsistent match (likely edited) → lower score.
    Uses inverse normalized variance as the robustness signal.
    """
    if sim_matrix.size == 0:
        return 0.0

    # Best match per source frame
    best_per_source = np.max(sim_matrix, axis=1)

    if len(best_per_source) < 2:
        return 50.0

    mean_val = float(np.mean(best_per_source))
    std_val = float(np.std(best_per_source))

    if mean_val <= 0:
        return 0.0

    # Coefficient of variation (normalized std)
    cv = std_val / max(mean_val, 1e-8)

    # Inverse: low CV → high robustness, high CV → low robustness
    # CV typically ranges from 0 to ~1.0 for these comparisons
    robustness = 1.0 - min(cv, 1.0)

    # Scale by mean similarity to avoid high robustness on uniformly-bad matches
    quality_factor = min(mean_val / 0.5, 1.0)  # Full weight if mean_sim >= 0.5

    score = float(np.clip(robustness * quality_factor * 100.0, 0.0, 100.0))
    return round(score, 2)


def compute_metadata_support(
    source_duration: Optional[float],
    candidate_duration: Optional[float],
    source_resolution: Optional[tuple],
    candidate_resolution: Optional[tuple],
) -> float:
    """
    Metadata Support Score (0–100).

    Optional signal from duration and resolution similarity.
    Returns 50 (neutral) if metadata is unavailable.
    """
    signals = []

    # Duration similarity
    if source_duration and candidate_duration and source_duration > 0 and candidate_duration > 0:
        ratio = min(source_duration, candidate_duration) / max(source_duration, candidate_duration)
        signals.append(ratio * 100.0)

    # Resolution similarity
    if source_resolution and candidate_resolution:
        src_pixels = source_resolution[0] * source_resolution[1]
        cand_pixels = candidate_resolution[0] * candidate_resolution[1]
        if src_pixels > 0 and cand_pixels > 0:
            ratio = min(src_pixels, cand_pixels) / max(src_pixels, cand_pixels)
            signals.append(ratio * 100.0)

    if not signals:
        return 50.0  # Neutral — no metadata available

    score = float(np.clip(np.mean(signals), 0.0, 100.0))
    return round(score, 2)


def compute_all_scores(
    sim_matrix: np.ndarray,
    alignment: AlignmentResult,
    source_duration: float,
    candidate_duration: float,
    source_resolution: Optional[tuple] = None,
    candidate_resolution: Optional[tuple] = None,
) -> SubScores:
    """
    Compute all sub-scores and the final weighted similarity score.

    Parameters
    ----------
    sim_matrix : np.ndarray
        (S, C) cosine similarity matrix.
    alignment : AlignmentResult
        Output from the comparator alignment step.
    source_duration, candidate_duration : float
        Video durations in seconds.
    source_resolution, candidate_resolution : tuple, optional
        (width, height) if available.

    Returns
    -------
    SubScores
        All sub-scores and the final weighted score.
    """
    scores = SubScores()

    scores.visual_similarity = compute_visual_similarity(sim_matrix)
    scores.temporal_sequence = compute_temporal_sequence(sim_matrix, alignment)
    scores.partial_overlap = compute_partial_overlap(alignment, source_duration, candidate_duration)
    scores.edit_robustness = compute_edit_robustness(sim_matrix)
    scores.metadata_support = compute_metadata_support(
        source_duration, candidate_duration,
        source_resolution, candidate_resolution,
    )

    # Weighted combination
    scores.final_score = round(
        scores.visual_similarity * W_VISUAL
        + scores.temporal_sequence * W_TEMPORAL
        + scores.partial_overlap * W_OVERLAP
        + scores.edit_robustness * W_ROBUSTNESS
        + scores.metadata_support * W_METADATA,
        2,
    )
    scores.final_score = float(np.clip(scores.final_score, 0.0, 100.0))

    logger.debug(
        "Sub-scores: visual=%.1f temporal=%.1f overlap=%.1f robustness=%.1f "
        "metadata=%.1f → final=%.1f",
        scores.visual_similarity, scores.temporal_sequence,
        scores.partial_overlap, scores.edit_robustness,
        scores.metadata_support, scores.final_score,
    )

    return scores
