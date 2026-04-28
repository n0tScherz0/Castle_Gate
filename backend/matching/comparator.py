# backend/matching/comparator.py
# Purpose: Cosine similarity computation, similarity matrix construction,
#          sliding window alignment, and top-K frame pair identification.

import logging
from dataclasses import dataclass, field
from typing import List, Tuple

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

logger = logging.getLogger(__name__)


@dataclass
class AlignmentResult:
    """Result of temporal alignment between source and candidate."""
    similarity_matrix: np.ndarray           # (S, C) full similarity matrix
    best_window_start: int                  # Start index in candidate
    best_window_end: int                    # End index in candidate
    best_window_score: float                # Mean similarity in best window
    top_pairs: List[Tuple[int, int, float]] = field(default_factory=list)
    # List of (source_idx, candidate_idx, similarity) for top-K pairs
    overlap_ratio: float = 0.0              # Fraction of source covered


def compute_similarity_matrix(
    source_embeddings: np.ndarray,
    candidate_embeddings: np.ndarray,
) -> np.ndarray:
    """
    Compute pairwise cosine similarity between all source and candidate frames.

    Parameters
    ----------
    source_embeddings : np.ndarray
        Shape (S, D) — S source frames, D embedding dimensions.
    candidate_embeddings : np.ndarray
        Shape (C, D) — C candidate frames, D embedding dimensions.

    Returns
    -------
    np.ndarray
        Similarity matrix of shape (S, C), values in [-1, 1].
    """
    sim_matrix = cosine_similarity(source_embeddings, candidate_embeddings)
    logger.debug(
        "Similarity matrix shape: %s, min=%.4f, max=%.4f, mean=%.4f",
        sim_matrix.shape, sim_matrix.min(), sim_matrix.max(), sim_matrix.mean(),
    )
    return sim_matrix


def find_best_alignment(
    sim_matrix: np.ndarray,
    top_k: int = 5,
) -> AlignmentResult:
    """
    Find the best temporal alignment between source and candidate using
    a sliding window approach.

    The window size equals the number of source frames. We slide it across
    candidate frames and find the position that maximizes mean best-match
    similarity.

    Also identifies top-K matching frame pairs for preview generation.

    Parameters
    ----------
    sim_matrix : np.ndarray
        Shape (S, C) similarity matrix.
    top_k : int
        Number of top matching frame pairs to return.

    Returns
    -------
    AlignmentResult
        Contains the similarity matrix, best window position, and top pairs.
    """
    num_source, num_candidate = sim_matrix.shape

    result = AlignmentResult(
        similarity_matrix=sim_matrix,
        best_window_start=0,
        best_window_end=min(num_source, num_candidate) - 1,
        best_window_score=0.0,
    )

    if num_candidate == 0 or num_source == 0:
        return result

    # ── Sliding window alignment ─────────────────────────────────────────────
    # Window size = num_source (we try to align source-length segments of candidate)
    window_size = min(num_source, num_candidate)
    best_score = -1.0
    best_start = 0

    if num_candidate >= window_size:
        num_windows = num_candidate - window_size + 1
        for start in range(num_windows):
            end = start + window_size
            # For each source frame, find its best match in this candidate window
            window_slice = sim_matrix[:, start:end]
            # Mean of the best match per source frame
            best_per_source = np.max(window_slice, axis=1)
            window_score = float(np.mean(best_per_source))

            if window_score > best_score:
                best_score = window_score
                best_start = start
    else:
        # Candidate is shorter than source — use the full candidate
        best_per_source = np.max(sim_matrix, axis=1)
        best_score = float(np.mean(best_per_source))
        best_start = 0

    result.best_window_start = best_start
    result.best_window_end = best_start + window_size - 1
    result.best_window_score = best_score

    # Overlap ratio: how much of the source does the candidate cover
    if num_source > 0:
        # Count how many source frames have a good match (sim > 0.5) in the best window
        window_slice = sim_matrix[:, best_start:best_start + window_size]
        matched_source_frames = int(np.sum(np.max(window_slice, axis=1) > 0.5))
        result.overlap_ratio = matched_source_frames / num_source
    else:
        result.overlap_ratio = 0.0

    # ── Top-K frame pairs ────────────────────────────────────────────────────
    # Find the K highest similarity values across the entire matrix
    flat_indices = np.argsort(sim_matrix.ravel())[::-1]
    seen_source = set()
    seen_candidate = set()
    top_pairs = []

    for flat_idx in flat_indices:
        if len(top_pairs) >= top_k:
            break
        s_idx = int(flat_idx // num_candidate)
        c_idx = int(flat_idx % num_candidate)
        # Allow each source/candidate frame to appear at most once in top pairs
        if s_idx not in seen_source and c_idx not in seen_candidate:
            score = float(sim_matrix[s_idx, c_idx])
            top_pairs.append((s_idx, c_idx, score))
            seen_source.add(s_idx)
            seen_candidate.add(c_idx)

    result.top_pairs = top_pairs

    logger.debug(
        "Alignment: best_window=[%d:%d], score=%.4f, overlap=%.2f, top_pairs=%d",
        result.best_window_start, result.best_window_end,
        result.best_window_score, result.overlap_ratio, len(top_pairs),
    )

    return result
