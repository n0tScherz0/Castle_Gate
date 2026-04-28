# backend/matching/engine.py
# Purpose: Core orchestrator — coordinates the full matching pipeline from
#          frame extraction through classification for all candidates.

import logging
import os
import time
import uuid
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np

from backend.matching.classifier import classify_candidate
from backend.matching.comparator import compute_similarity_matrix, find_best_alignment
from backend.matching.embedder import generate_embeddings
from backend.matching.extractor import ExtractedFrames, extract_frames
from backend.matching.models import (
    CandidateMatchResult,
    FramePair,
    MatchingResponse,
    PlatformDecision,
)
from backend.matching.scorer import SubScores, compute_all_scores
from backend.matching.utils import FRAME_PREVIEW_DIR, ensure_dirs, get_video_metadata

logger = logging.getLogger(__name__)


def _save_frame_preview(
    frame: np.ndarray,
    label: str,
) -> str:
    """
    Save a single frame as a JPEG image to the frame_previews directory.
    Returns the relative URL path for frontend serving.
    """
    ensure_dirs()
    filename = f"{label}_{uuid.uuid4().hex[:8]}.jpg"
    filepath = FRAME_PREVIEW_DIR / filename
    cv2.imwrite(str(filepath), frame)
    # Return path relative to the static mount point
    return f"/static/frame_previews/{filename}"


def _build_frame_pairs(
    source_extracted: ExtractedFrames,
    candidate_extracted: ExtractedFrames,
    top_pairs: List[Tuple[int, int, float]],
) -> List[FramePair]:
    """
    Save top matched frame pair images to disk and build FramePair objects.
    """
    frame_pairs = []

    for s_idx, c_idx, sim_score in top_pairs:
        if s_idx >= len(source_extracted.frames) or c_idx >= len(candidate_extracted.frames):
            continue

        src_path = _save_frame_preview(source_extracted.frames[s_idx], "src")
        cand_path = _save_frame_preview(candidate_extracted.frames[c_idx], "cand")

        frame_pairs.append(FramePair(
            source_frame_timestamp=source_extracted.timestamps[s_idx],
            candidate_frame_timestamp=candidate_extracted.timestamps[c_idx],
            similarity_score=round(sim_score, 4),
            source_frame_path=src_path,
            candidate_frame_path=cand_path,
        ))

    return frame_pairs


def _make_platform_decision(
    results: List[CandidateMatchResult],
) -> PlatformDecision:
    """
    Produce a single platform-level decision from all candidate results.

    - Any Strong Match with confidence ≥ 0.75 → "Remove"
    - Any Strong Match (lower confidence) or Match → "Send to Manual Review"
    - Otherwise → "No Action"
    """
    if not results:
        return PlatformDecision(
            decision="No Action",
            reason="No candidates were evaluated.",
            top_candidate=None,
        )

    # Sort by final score descending (already sorted, but be safe)
    sorted_results = sorted(results, key=lambda r: r.final_similarity_score, reverse=True)
    top = sorted_results[0]

    # Check for strong match with high confidence
    for r in sorted_results:
        if r.classification_label == "Strong Match" and r.confidence_score >= 0.75:
            return PlatformDecision(
                decision="Remove",
                reason=(
                    f"Strong match detected (score: {r.final_similarity_score:.1f}, "
                    f"confidence: {r.confidence_score:.0%}). "
                    f"Immediate action recommended."
                ),
                top_candidate=r,
            )

    # Check for strong match with lower confidence or any match
    for r in sorted_results:
        if r.classification_label == "Strong Match":
            return PlatformDecision(
                decision="Send to Manual Review",
                reason=(
                    f"Strong match detected but confidence is below threshold "
                    f"(score: {r.final_similarity_score:.1f}, "
                    f"confidence: {r.confidence_score:.0%}). Manual review needed."
                ),
                top_candidate=r,
            )
        if r.classification_label == "Match":
            return PlatformDecision(
                decision="Send to Manual Review",
                reason=(
                    f"Match detected (score: {r.final_similarity_score:.1f}, "
                    f"confidence: {r.confidence_score:.0%}). Manual review recommended."
                ),
                top_candidate=r,
            )

    return PlatformDecision(
        decision="No Action",
        reason=(
            f"No significant matches found. Top candidate scored "
            f"{top.final_similarity_score:.1f} ({top.classification_label})."
        ),
        top_candidate=top if top.final_similarity_score >= 20.0 else None,
    )


def run_matching(
    source_video_path: str,
    candidate_video_paths: List[str],
    frame_interval_seconds: float = 1.0,
    use_scene_detection: bool = False,
    top_k_frame_pairs: int = 5,
) -> MatchingResponse:
    """
    Run the full video matching pipeline.

    Parameters
    ----------
    source_video_path : str
        Path to the uploaded source video.
    candidate_video_paths : List[str]
        Paths to all candidate videos to compare against.
    frame_interval_seconds : float
        Frame extraction interval (seconds).
    use_scene_detection : bool
        Use scene-change detection instead of fixed intervals.
    top_k_frame_pairs : int
        Number of top frame pairs to save for preview.

    Returns
    -------
    MatchingResponse
        Full structured response with results for all candidates.

    Raises
    ------
    ValueError
        If the source video cannot be processed at all.
    """
    start_time = time.time()
    errors: List[str] = []
    results: List[CandidateMatchResult] = []

    logger.info(
        "Starting matching: source=%s, candidates=%d",
        source_video_path, len(candidate_video_paths),
    )

    # ── Step 1: Validate source video exists ─────────────────────────────────
    if not os.path.isfile(source_video_path):
        raise ValueError(f"Source video not found: {source_video_path}")

    # ── Step 2: Extract source frames ────────────────────────────────────────
    try:
        source_extracted = extract_frames(
            source_video_path,
            interval_seconds=frame_interval_seconds,
            use_scene_detection=use_scene_detection,
        )
    except Exception as e:
        raise ValueError(f"Cannot process source video: {e}")

    logger.info("Source: extracted %d frames from %s", len(source_extracted.frames), source_video_path)

    # ── Step 3: Generate source embeddings ───────────────────────────────────
    try:
        source_embeddings, source_timestamps = generate_embeddings(
            source_extracted.frames,
            source_extracted.timestamps,
            source_video_path,
        )
    except Exception as e:
        raise ValueError(f"Cannot generate source embeddings: {e}")

    # Get source metadata
    source_meta = get_video_metadata(source_video_path)
    source_duration = source_extracted.duration
    source_resolution = None
    if source_meta["width"] and source_meta["height"]:
        source_resolution = (source_meta["width"], source_meta["height"])

    # ── Step 4: Process each candidate ───────────────────────────────────────
    for idx, candidate_path in enumerate(candidate_video_paths):
        logger.info(
            "Processing candidate %d/%d: %s",
            idx + 1, len(candidate_video_paths), candidate_path,
        )

        try:
            result = _process_single_candidate(
                source_extracted=source_extracted,
                source_embeddings=source_embeddings,
                source_timestamps=source_timestamps,
                source_duration=source_duration,
                source_resolution=source_resolution,
                candidate_path=candidate_path,
                frame_interval_seconds=frame_interval_seconds,
                use_scene_detection=use_scene_detection,
                top_k=top_k_frame_pairs,
            )
            results.append(result)

        except Exception as e:
            error_msg = f"Candidate {candidate_path}: {type(e).__name__}: {e}"
            logger.error(error_msg)
            errors.append(error_msg)

    # ── Step 5: Sort results and build response ──────────────────────────────
    results.sort(key=lambda r: r.final_similarity_score, reverse=True)
    platform_decision = _make_platform_decision(results)
    elapsed = time.time() - start_time

    logger.info(
        "Matching complete: %d/%d candidates processed, decision=%s, time=%.1fs",
        len(results), len(candidate_video_paths),
        platform_decision.decision, elapsed,
    )

    return MatchingResponse(
        source_video_path=source_video_path,
        candidates_evaluated=len(results),
        results=results,
        platform_decision=platform_decision,
        processing_time_seconds=round(elapsed, 2),
        errors=errors,
    )


def _process_single_candidate(
    source_extracted: ExtractedFrames,
    source_embeddings: np.ndarray,
    source_timestamps: List[float],
    source_duration: float,
    source_resolution: Optional[Tuple[int, int]],
    candidate_path: str,
    frame_interval_seconds: float,
    use_scene_detection: bool,
    top_k: int,
) -> CandidateMatchResult:
    """
    Process a single candidate through the full pipeline:
    extract → embed → compare → score → classify.
    """
    # Validate file exists
    if not os.path.isfile(candidate_path):
        raise FileNotFoundError(f"Candidate video not found: {candidate_path}")

    # Extract candidate frames
    candidate_extracted = extract_frames(
        candidate_path,
        interval_seconds=frame_interval_seconds,
        use_scene_detection=use_scene_detection,
    )

    logger.debug(
        "Candidate %s: extracted %d frames",
        candidate_path, len(candidate_extracted.frames),
    )

    # Generate candidate embeddings
    candidate_embeddings, candidate_timestamps = generate_embeddings(
        candidate_extracted.frames,
        candidate_extracted.timestamps,
        candidate_path,
    )

    # Compute similarity matrix
    sim_matrix = compute_similarity_matrix(source_embeddings, candidate_embeddings)

    # Find best alignment
    alignment = find_best_alignment(sim_matrix, top_k=top_k)

    # Get candidate metadata
    candidate_meta = get_video_metadata(candidate_path)
    candidate_duration = candidate_extracted.duration
    candidate_resolution = None
    if candidate_meta["width"] and candidate_meta["height"]:
        candidate_resolution = (candidate_meta["width"], candidate_meta["height"])

    # Compute all sub-scores
    scores: SubScores = compute_all_scores(
        sim_matrix=sim_matrix,
        alignment=alignment,
        source_duration=source_duration,
        candidate_duration=candidate_duration,
        source_resolution=source_resolution,
        candidate_resolution=candidate_resolution,
    )

    # Classify
    classification = classify_candidate(scores)

    # Build frame pair previews
    frame_pairs = _build_frame_pairs(
        source_extracted, candidate_extracted, alignment.top_pairs,
    )

    return CandidateMatchResult(
        candidate_video_path=candidate_path,
        final_similarity_score=scores.final_score,
        visual_similarity_score=scores.visual_similarity,
        temporal_sequence_score=scores.temporal_sequence,
        partial_overlap_score=scores.partial_overlap,
        edit_robustness_score=scores.edit_robustness,
        metadata_support_score=scores.metadata_support,
        classification_label=classification["classification_label"],
        confidence_score=classification["confidence_score"],
        recommended_action=classification["recommended_action"],
        explanation_summary=classification["explanation_summary"],
        top_frame_pairs=frame_pairs,
    )
