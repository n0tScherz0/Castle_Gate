# backend/matching/extractor.py
# Purpose: Frame extraction from video files using OpenCV.
# Supports fixed-interval and scene-change-based extraction modes.

import logging
from dataclasses import dataclass, field
from typing import List, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class ExtractedFrames:
    """Container for extracted frames and their timestamps."""
    frames: List[np.ndarray] = field(default_factory=list)
    timestamps: List[float] = field(default_factory=list)
    video_path: str = ""
    fps: float = 0.0
    total_frames: int = 0
    duration: float = 0.0


def extract_frames(
    video_path: str,
    interval_seconds: float = 1.0,
    use_scene_detection: bool = False,
    scene_threshold: float = 30.0,
    max_frames: int = 300,
) -> ExtractedFrames:
    """
    Extract key frames from a video file.

    Parameters
    ----------
    video_path : str
        Path to the video file on disk.
    interval_seconds : float
        For fixed-interval mode: extract one frame every N seconds.
    use_scene_detection : bool
        If True, use frame-difference thresholding instead of fixed intervals.
    scene_threshold : float
        Mean absolute difference threshold for scene-change detection.
    max_frames : int
        Safety cap to prevent memory issues on very long videos.

    Returns
    -------
    ExtractedFrames
        Container with frames (as numpy arrays), timestamps, and video metadata.

    Raises
    ------
    ValueError
        If the video file cannot be opened or contains no readable frames.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Cannot open video file: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS)
    total_frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    if fps <= 0:
        cap.release()
        raise ValueError(f"Invalid FPS ({fps}) for video: {video_path}")

    duration = total_frame_count / fps if total_frame_count > 0 else 0.0

    logger.debug(
        "Video: %s | FPS=%.2f | Frames=%d | Duration=%.1fs | Resolution=%dx%d",
        video_path, fps, total_frame_count, duration, width, height,
    )

    result = ExtractedFrames(
        video_path=video_path,
        fps=fps,
        total_frames=total_frame_count,
        duration=duration,
    )

    if use_scene_detection:
        _extract_scene_based(cap, result, fps, scene_threshold, max_frames)
    else:
        _extract_fixed_interval(cap, result, fps, interval_seconds, max_frames)

    cap.release()

    if not result.frames:
        raise ValueError(f"No frames could be extracted from: {video_path}")

    logger.debug(
        "Extracted %d frames from %s (mode=%s)",
        len(result.frames), video_path,
        "scene_detection" if use_scene_detection else "fixed_interval",
    )

    return result


def _extract_fixed_interval(
    cap: cv2.VideoCapture,
    result: ExtractedFrames,
    fps: float,
    interval_seconds: float,
    max_frames: int,
) -> None:
    """Extract one frame per interval_seconds."""
    frame_interval = max(1, int(fps * interval_seconds))
    frame_idx = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % frame_interval == 0:
            timestamp = frame_idx / fps
            result.frames.append(frame)
            result.timestamps.append(timestamp)

            if len(result.frames) >= max_frames:
                logger.debug("Reached max_frames=%d, stopping extraction.", max_frames)
                break

        frame_idx += 1


def _extract_scene_based(
    cap: cv2.VideoCapture,
    result: ExtractedFrames,
    fps: float,
    threshold: float,
    max_frames: int,
) -> None:
    """Extract frames at scene changes detected by frame-difference thresholding."""
    prev_gray = None
    frame_idx = 0
    # Always include the first frame
    min_frame_gap = max(1, int(fps * 0.3))  # At least 0.3s between frames
    last_extracted_idx = -min_frame_gap  # Allow first frame

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray_small = cv2.resize(gray, (160, 120))  # Downsample for speed

        if prev_gray is None:
            # Always capture the first frame
            timestamp = frame_idx / fps
            result.frames.append(frame)
            result.timestamps.append(timestamp)
            last_extracted_idx = frame_idx
            prev_gray = gray_small
            frame_idx += 1
            continue

        # Compute mean absolute difference
        diff = cv2.absdiff(gray_small, prev_gray)
        mean_diff = float(np.mean(diff))

        if mean_diff > threshold and (frame_idx - last_extracted_idx) >= min_frame_gap:
            timestamp = frame_idx / fps
            result.frames.append(frame)
            result.timestamps.append(timestamp)
            last_extracted_idx = frame_idx

            if len(result.frames) >= max_frames:
                logger.debug("Reached max_frames=%d in scene mode.", max_frames)
                break

        prev_gray = gray_small
        frame_idx += 1

    # If scene detection found very few frames, fall back to interval-based
    if len(result.frames) < 3 and result.total_frames > 0:
        logger.debug(
            "Scene detection found only %d frames, supplementing with interval extraction.",
            len(result.frames),
        )
        result.frames.clear()
        result.timestamps.clear()
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        _extract_fixed_interval(cap, result, fps, 1.0, max_frames)
