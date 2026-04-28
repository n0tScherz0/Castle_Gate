# backend/matching/embedder.py
# Purpose: Visual embedding generation for extracted video frames.
#
# Primary model: CLIP (openai/clip-vit-base-patch32) via the transformers library.
# Fallback model: ResNet-50 (torchvision) with the final classification layer
#     removed, used when CLIP/transformers is unavailable or fails to load.
#
# All embeddings are normalized to unit vectors before being returned.
# Embeddings are cached per video path + mtime to avoid recomputation.

import logging
from typing import List, Optional, Tuple

import numpy as np
import torch
from PIL import Image

from backend.matching.utils import (
    load_cached_embeddings,
    save_cached_embeddings,
)

logger = logging.getLogger(__name__)

# ── Global model singletons (lazy-loaded) ────────────────────────────────────
_clip_model = None
_clip_processor = None
_resnet_model = None
_resnet_transforms = None
_active_backend: Optional[str] = None  # "clip" or "resnet"
_device: Optional[torch.device] = None


def _get_device() -> torch.device:
    """Select the best available torch device."""
    global _device
    if _device is None:
        if torch.cuda.is_available():
            _device = torch.device("cuda")
        else:
            _device = torch.device("cpu")
        logger.info("Embedder using device: %s", _device)
    return _device


def _load_clip():
    """
    Attempt to load CLIP model via the transformers library.
    Returns (model, processor) or raises ImportError/Exception on failure.
    """
    global _clip_model, _clip_processor
    if _clip_model is not None:
        return _clip_model, _clip_processor

    try:
        from transformers import CLIPModel, CLIPProcessor
        model_name = "openai/clip-vit-base-patch32"
        logger.info("Loading CLIP model: %s", model_name)
        _clip_processor = CLIPProcessor.from_pretrained(model_name)
        _clip_model = CLIPModel.from_pretrained(model_name)
        _clip_model.eval()
        _clip_model.to(_get_device())
        logger.info("CLIP model loaded successfully.")
        return _clip_model, _clip_processor
    except Exception as e:
        logger.warning("CLIP load failed: %s. Will try fallback.", e)
        raise


def _load_resnet():
    """
    Load ResNet-50 with the final classification layer removed.
    This is the fallback when CLIP is unavailable.
    Returns (model, transforms).
    """
    global _resnet_model, _resnet_transforms
    if _resnet_model is not None:
        return _resnet_model, _resnet_transforms

    import torchvision.models as models
    import torchvision.transforms as T

    logger.info("Loading fallback model: ResNet-50 (no classification head)")
    base = models.resnet50(weights=models.ResNet50_Weights.DEFAULT)
    # Remove the final FC layer — output is a 2048-dim feature vector
    _resnet_model = torch.nn.Sequential(*list(base.children())[:-1])
    _resnet_model.eval()
    _resnet_model.to(_get_device())

    _resnet_transforms = T.Compose([
        T.Resize(256),
        T.CenterCrop(224),
        T.ToTensor(),
        T.Normalize(mean=[0.485, 0.456, 0.406],
                     std=[0.229, 0.224, 0.225]),
    ])

    logger.info("ResNet-50 fallback model loaded.")
    return _resnet_model, _resnet_transforms


def _init_backend() -> str:
    """Initialize the embedding backend. Try CLIP first, fall back to ResNet."""
    global _active_backend
    if _active_backend is not None:
        return _active_backend

    try:
        _load_clip()
        _active_backend = "clip"
    except Exception:
        _load_resnet()
        _active_backend = "resnet"

    logger.info("Active embedding backend: %s", _active_backend)
    return _active_backend


def _frames_to_pil(frames: List[np.ndarray]) -> List[Image.Image]:
    """Convert BGR numpy frames to RGB PIL Images."""
    import cv2
    pil_images = []
    for frame in frames:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pil_images.append(Image.fromarray(rgb))
    return pil_images


def _embed_clip(pil_images: List[Image.Image], batch_size: int = 16) -> np.ndarray:
    """Generate CLIP embeddings for a list of PIL images."""
    model, processor = _load_clip()
    device = _get_device()
    all_embeddings = []

    for i in range(0, len(pil_images), batch_size):
        batch = pil_images[i:i + batch_size]
        # Process images only — do NOT pass padding=True (that's for text)
        inputs = processor(images=batch, return_tensors="pt")
        pixel_values = inputs["pixel_values"].to(device)

        with torch.no_grad():
            # Pass only pixel_values to avoid unexpected keys
            image_features = model.get_image_features(pixel_values=pixel_values)

        # Handle case where output is a structured object vs raw tensor
        if hasattr(image_features, "pooler_output"):
            embeddings = image_features.pooler_output.cpu().numpy()
        elif hasattr(image_features, "last_hidden_state"):
            # Use mean pooling over sequence dimension
            embeddings = image_features.last_hidden_state.mean(dim=1).cpu().numpy()
        elif isinstance(image_features, torch.Tensor):
            embeddings = image_features.cpu().numpy()
        else:
            raise RuntimeError(
                f"Unexpected CLIP output type: {type(image_features)}. "
                "Cannot extract embeddings."
            )

        all_embeddings.append(embeddings)

    result = np.vstack(all_embeddings)  # (N, embed_dim)
    return result


def _embed_resnet(pil_images: List[Image.Image], batch_size: int = 16) -> np.ndarray:
    """Generate ResNet-50 embeddings for a list of PIL images."""
    model, transforms = _load_resnet()
    device = _get_device()
    all_embeddings = []

    for i in range(0, len(pil_images), batch_size):
        batch = pil_images[i:i + batch_size]
        tensors = torch.stack([transforms(img) for img in batch])
        tensors = tensors.to(device)

        with torch.no_grad():
            features = model(tensors)  # (batch, 2048, 1, 1)

        features = features.squeeze(-1).squeeze(-1)  # (batch, 2048)
        all_embeddings.append(features.cpu().numpy())

    result = np.vstack(all_embeddings)
    return result


def _normalize(embeddings: np.ndarray) -> np.ndarray:
    """L2-normalize each embedding to a unit vector."""
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    # Prevent division by zero
    norms = np.maximum(norms, 1e-8)
    return embeddings / norms


def generate_embeddings(
    frames: List[np.ndarray],
    timestamps: List[float],
    video_path: str,
    batch_size: int = 16,
) -> Tuple[np.ndarray, List[float]]:
    """
    Generate normalized visual embeddings for a list of video frames.

    Uses disk cache keyed by video_path + mtime. If cached embeddings are
    found, they are returned immediately without recomputation.

    Parameters
    ----------
    frames : List[np.ndarray]
        BGR frames as numpy arrays.
    timestamps : List[float]
        Corresponding timestamps in seconds.
    video_path : str
        Original video path (used for cache key).
    batch_size : int
        Number of frames per forward pass.

    Returns
    -------
    Tuple[np.ndarray, List[float]]
        (embeddings array of shape (N, D), list of timestamps)

    Raises
    ------
    RuntimeError
        If embedding generation fails or produces zero/invalid vectors.
    """
    # Check cache first
    cached = load_cached_embeddings(video_path)
    if cached is not None:
        emb = cached["embeddings"]
        ts = cached["timestamps"]
        if len(emb) > 0 and len(ts) > 0:
            logger.debug("Using cached embeddings for %s (%d vectors)", video_path, len(emb))
            return emb, ts

    if not frames:
        raise RuntimeError(f"No frames provided for embedding: {video_path}")

    backend = _init_backend()
    pil_images = _frames_to_pil(frames)

    logger.debug("Generating embeddings for %d frames via %s", len(pil_images), backend)

    if backend == "clip":
        raw_embeddings = _embed_clip(pil_images, batch_size)
    else:
        raw_embeddings = _embed_resnet(pil_images, batch_size)

    # Validate: no zero vectors
    zero_mask = np.all(raw_embeddings == 0, axis=1)
    if np.any(zero_mask):
        num_zero = int(np.sum(zero_mask))
        raise RuntimeError(
            f"Embedding produced {num_zero} zero vector(s) for {video_path}. "
            "This indicates a model failure."
        )

    embeddings = _normalize(raw_embeddings)

    logger.debug(
        "Embeddings generated: shape=%s, backend=%s, video=%s",
        embeddings.shape, backend, video_path,
    )

    # Cache to disk
    save_cached_embeddings(video_path, embeddings, timestamps)

    return embeddings, timestamps
