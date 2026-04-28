# backend/matching/models.py
# Purpose: Pydantic models for all matching engine inputs and outputs.

from typing import List, Optional

from pydantic import BaseModel, Field


class FramePair(BaseModel):
    """A pair of matched frames from source and candidate videos."""
    source_frame_timestamp: float
    candidate_frame_timestamp: float
    similarity_score: float
    source_frame_path: str      # Saved to disk for frontend preview
    candidate_frame_path: str   # Saved to disk for frontend preview


class CandidateMatchResult(BaseModel):
    """Full matching result for a single candidate video."""
    candidate_video_path: str
    final_similarity_score: float = Field(ge=0.0, le=100.0)
    visual_similarity_score: float = Field(ge=0.0, le=100.0)
    temporal_sequence_score: float = Field(ge=0.0, le=100.0)
    partial_overlap_score: float = Field(ge=0.0, le=100.0)
    edit_robustness_score: float = Field(ge=0.0, le=100.0)
    metadata_support_score: float = Field(ge=0.0, le=100.0)
    classification_label: str       # Strong Match / Match / Weak Match / Unrelated
    confidence_score: float = Field(ge=0.0, le=1.0)
    recommended_action: str
    explanation_summary: str
    top_frame_pairs: List[FramePair] = Field(default_factory=list)


class PlatformDecision(BaseModel):
    """Platform-level aggregated decision across all candidates."""
    decision: str       # "Remove" | "Send to Manual Review" | "No Action"
    reason: str
    top_candidate: Optional[CandidateMatchResult] = None


class MatchingResponse(BaseModel):
    """Full response from the matching engine."""
    source_video_path: str
    candidates_evaluated: int
    results: List[CandidateMatchResult]     # Ranked by final_similarity_score descending
    platform_decision: PlatformDecision
    processing_time_seconds: float
    errors: List[str] = Field(default_factory=list)


class MatchRequest(BaseModel):
    """Request body for POST /match."""
    source_video_path: str
    candidate_video_paths: List[str]
    frame_interval_seconds: float = Field(default=1.0, gt=0.0)
    use_scene_detection: bool = False
    top_k_frame_pairs: int = Field(default=5, ge=1, le=20)
