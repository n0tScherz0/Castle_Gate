# backend/routes/matching.py
# Purpose: FastAPI endpoint for the video matching engine.
# Endpoint: POST /match

import logging
import time

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from backend.db.database import SessionLocal
from backend.matching.engine import run_matching
from backend.matching.models import MatchingResponse, MatchRequest

logger = logging.getLogger(__name__)

router = APIRouter(tags=["matching"])


def _persist_results(response: MatchingResponse) -> None:
    """
    Persist matching results to the match_results table.
    Uses a dedicated session to avoid coupling with request lifecycle.
    """
    db = SessionLocal()
    try:
        platform_decision = response.platform_decision.decision

        for result in response.results:
            db.execute(
                text("""
                    INSERT INTO match_results (
                        source_video_path, candidate_video_path,
                        final_similarity_score, visual_similarity_score,
                        temporal_sequence_score, partial_overlap_score,
                        edit_robustness_score, metadata_support_score,
                        classification_label, confidence_score,
                        recommended_action, explanation_summary,
                        platform_decision
                    ) VALUES (
                        :source, :candidate,
                        :final, :visual, :temporal, :overlap,
                        :robustness, :metadata,
                        :label, :confidence, :action, :explanation,
                        :decision
                    )
                """),
                {
                    "source": response.source_video_path,
                    "candidate": result.candidate_video_path,
                    "final": result.final_similarity_score,
                    "visual": result.visual_similarity_score,
                    "temporal": result.temporal_sequence_score,
                    "overlap": result.partial_overlap_score,
                    "robustness": result.edit_robustness_score,
                    "metadata": result.metadata_support_score,
                    "label": result.classification_label,
                    "confidence": result.confidence_score,
                    "action": result.recommended_action,
                    "explanation": result.explanation_summary,
                    "decision": platform_decision,
                },
            )

        db.commit()
        logger.info(
            "Persisted %d match results for source=%s",
            len(response.results), response.source_video_path,
        )
    except Exception as e:
        db.rollback()
        logger.error("Failed to persist match results: %s", e)
    finally:
        db.close()


@router.post("/match", response_model=MatchingResponse)
def match_videos(request: MatchRequest) -> MatchingResponse:
    """
    Run the video matching engine on a source video against candidate videos.

    Accepts paths to a source video and one or more candidate videos.
    Extracts frames, generates embeddings, computes similarity, scores,
    classifies, and returns structured results.

    Returns 200 with partial results if some candidates fail.
    Returns 500 only if the source video itself cannot be processed.
    """
    logger.info(
        "POST /match: source=%s, candidates=%d, interval=%.1fs, scene=%s, top_k=%d",
        request.source_video_path,
        len(request.candidate_video_paths),
        request.frame_interval_seconds,
        request.use_scene_detection,
        request.top_k_frame_pairs,
    )

    try:
        response = run_matching(
            source_video_path=request.source_video_path,
            candidate_video_paths=request.candidate_video_paths,
            frame_interval_seconds=request.frame_interval_seconds,
            use_scene_detection=request.use_scene_detection,
            top_k_frame_pairs=request.top_k_frame_pairs,
        )
    except ValueError as e:
        # Source video processing failure → 500
        logger.error("Source video processing failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        logger.exception("Unexpected error in matching engine")
        raise HTTPException(status_code=500, detail=f"Internal error: {e}")

    # Persist results to database (non-blocking, errors logged but don't fail request)
    _persist_results(response)

    logger.info(
        "POST /match complete: %d results, decision=%s, time=%.1fs",
        len(response.results),
        response.platform_decision.decision,
        response.processing_time_seconds,
    )

    return response
