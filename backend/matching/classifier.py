# backend/matching/classifier.py
# Purpose: Decision layer — classification labels, confidence scores,
#          recommended actions, and explanation summaries.

import logging

import numpy as np

from backend.matching.scorer import SubScores

logger = logging.getLogger(__name__)

# ── Threshold boundaries ─────────────────────────────────────────────────────
STRONG_MATCH_THRESHOLD = 85.0
MATCH_THRESHOLD = 65.0
WEAK_MATCH_THRESHOLD = 40.0

THRESHOLDS = [STRONG_MATCH_THRESHOLD, MATCH_THRESHOLD, WEAK_MATCH_THRESHOLD]


def classify_label(final_score: float) -> str:
    """
    Assign a classification label based on the final similarity score.

    | Final Score | Label        |
    |-------------|--------------|
    | ≥ 85        | Strong Match |
    | 65–84       | Match        |
    | 40–64       | Weak Match   |
    | < 40        | Unrelated    |
    """
    if final_score >= STRONG_MATCH_THRESHOLD:
        return "Strong Match"
    elif final_score >= MATCH_THRESHOLD:
        return "Match"
    elif final_score >= WEAK_MATCH_THRESHOLD:
        return "Weak Match"
    else:
        return "Unrelated"


def compute_confidence(scores: SubScores) -> float:
    """
    Compute a confidence score (0.0–1.0) that reflects:
    1. Distance from the nearest classification threshold boundary
    2. Consistency (agreement) across sub-scores

    If all sub-scores agree directionally, confidence is higher.
    If sub-scores conflict, confidence is lower.
    """
    final = scores.final_score

    # ── Margin from nearest threshold ────────────────────────────────────────
    distances = [abs(final - t) for t in THRESHOLDS]
    min_distance = min(distances)

    # Normalize: 0 at boundary → low confidence; far from boundary → high
    # Max meaningful distance is ~50 (e.g., score of 0 or 100)
    margin_confidence = min(min_distance / 25.0, 1.0)

    # ── Sub-score consistency ────────────────────────────────────────────────
    sub_scores = [
        scores.visual_similarity,
        scores.temporal_sequence,
        scores.partial_overlap,
        scores.edit_robustness,
    ]

    if len(sub_scores) >= 2:
        std_dev = float(np.std(sub_scores))
        mean_val = float(np.mean(sub_scores))

        # Coefficient of variation as inconsistency signal
        if mean_val > 0:
            cv = std_dev / mean_val
        else:
            cv = 1.0

        # Low CV → consistent → high confidence
        consistency = max(0.0, 1.0 - cv)
    else:
        consistency = 0.5

    # ── Blend ────────────────────────────────────────────────────────────────
    confidence = 0.5 * margin_confidence + 0.5 * consistency
    confidence = float(np.clip(confidence, 0.0, 1.0))

    logger.debug(
        "Confidence: margin=%.3f, consistency=%.3f → final=%.3f",
        margin_confidence, consistency, confidence,
    )

    return round(confidence, 3)


def recommend_action(label: str, confidence: float) -> str:
    """
    Assign a recommended action based on classification and confidence.

    - Strong Match + confidence ≥ 0.75 → "Remove Immediately"
    - Strong Match + confidence < 0.75 → "Review Manually"
    - Match                            → "Review Manually"
    - Weak Match + confidence ≥ 0.65   → "Monitor"
    - Weak Match + confidence < 0.65   → "Ignore"
    - Unrelated                        → "Ignore"
    """
    if label == "Strong Match":
        return "Remove Immediately" if confidence >= 0.75 else "Review Manually"
    elif label == "Match":
        return "Review Manually"
    elif label == "Weak Match":
        return "Monitor" if confidence >= 0.65 else "Ignore"
    else:
        return "Ignore"


def generate_explanation(scores: SubScores, label: str) -> str:
    """
    Generate a one-sentence explanation summary with injected real score values.
    """
    vs = scores.visual_similarity
    ts = scores.temporal_sequence
    po = scores.partial_overlap
    er = scores.edit_robustness
    final = scores.final_score

    if label == "Strong Match":
        return (
            f"High frame similarity ({vs:.1f}) and strong temporal alignment "
            f"({ts:.1f}) indicate likely repost (final score: {final:.1f})."
        )
    elif label == "Match":
        if ts >= 65:
            return (
                f"Moderate visual similarity ({vs:.1f}) with good temporal "
                f"alignment ({ts:.1f}) suggests probable content reuse "
                f"(final score: {final:.1f})."
            )
        else:
            return (
                f"Moderate visual similarity ({vs:.1f}) with low temporal "
                f"score ({ts:.1f}) suggests partial excerpt or heavily "
                f"edited clip (final score: {final:.1f})."
            )
    elif label == "Weak Match":
        if vs >= 50:
            return (
                f"Some visual similarity ({vs:.1f}) detected but weak "
                f"overall alignment (temporal: {ts:.1f}, overlap: {po:.1f}) "
                f"— may be loosely related content (final score: {final:.1f})."
            )
        else:
            return (
                f"Low visual similarity ({vs:.1f}) with partial signals "
                f"(overlap: {po:.1f}, robustness: {er:.1f}) — "
                f"unlikely to be the same content (final score: {final:.1f})."
            )
    else:
        return (
            f"Low similarity across all signals (visual: {vs:.1f}, "
            f"temporal: {ts:.1f}, overlap: {po:.1f}); "
            f"candidate is likely unrelated content (final score: {final:.1f})."
        )


def classify_candidate(scores: SubScores) -> dict:
    """
    Full classification pipeline for a single candidate.

    Returns
    -------
    dict with keys: classification_label, confidence_score,
                    recommended_action, explanation_summary
    """
    label = classify_label(scores.final_score)
    confidence = compute_confidence(scores)
    action = recommend_action(label, confidence)
    explanation = generate_explanation(scores, label)

    logger.debug(
        "Classification: label=%s, confidence=%.3f, action=%s",
        label, confidence, action,
    )

    return {
        "classification_label": label,
        "confidence_score": confidence,
        "recommended_action": action,
        "explanation_summary": explanation,
    }
