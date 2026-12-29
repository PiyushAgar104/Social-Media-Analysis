from __future__ import annotations

import io
import logging
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .config import settings

logger = logging.getLogger(__name__)
_runtime: tuple[Any, Any, Any, int, int] | None = None
_runtime_lock = threading.Lock()
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/x-msvideo"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi"}


class DeepfakeUnavailable(RuntimeError):
    pass


class InvalidMedia(ValueError):
    pass


def _load_runtime() -> tuple[Any, Any, Any, int, int]:
    global _runtime
    if _runtime is not None:
        return _runtime
    with _runtime_lock:
        if _runtime is not None:
            return _runtime
        try:
            import torch
            from transformers import AutoImageProcessor, AutoModelForImageClassification
        except ImportError as error:
            raise DeepfakeUnavailable(
                "Install requirements-deepfake.txt to enable local deepfake inference."
            ) from error
        model_id = settings.DEEPFAKE_MODEL_ID.strip()
        if not model_id:
            raise DeepfakeUnavailable("Set DEEPFAKE_MODEL_ID to an available model.")
        cache_dir = settings.DEEPFAKE_CACHE_DIR.strip() or None
        try:
            processor = AutoImageProcessor.from_pretrained(
                model_id,
                revision=settings.DEEPFAKE_MODEL_REVISION,
                cache_dir=cache_dir,
            )
            model = AutoModelForImageClassification.from_pretrained(
                model_id,
                revision=settings.DEEPFAKE_MODEL_REVISION,
                cache_dir=cache_dir,
                use_safetensors=True,
            )
        except Exception as error:
            logger.exception("Could not load deepfake model %s", model_id)
            raise DeepfakeUnavailable(
                f"Could not load {model_id}; check model access and network connectivity "
                f"({type(error).__name__})."
            ) from None

        labels = {int(index): str(label).strip() for index, label in model.config.id2label.items()}
        fake_indexes = [index for index, label in labels.items() if "fake" in label.lower()]
        real_indexes = [index for index, label in labels.items() if "real" in label.lower()]
        if len(fake_indexes) != 1 or len(real_indexes) != 1 or fake_indexes[0] == real_indexes[0]:
            raise DeepfakeUnavailable("The configured model must expose one real and one fake class.")
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model.to(device)
        model.eval()
        _runtime = (torch, processor, model, fake_indexes[0], real_indexes[0])
        return _runtime


def _decode_image(image_bytes: bytes) -> Any:
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError as error:
        raise DeepfakeUnavailable(
            "Install requirements-deepfake.txt to enable image decoding."
        ) from error

    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            if source.width * source.height > 40_000_000:
                raise InvalidMedia("Image dimensions exceed the 40-megapixel limit.")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.load()
            return image
    except InvalidMedia:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise InvalidMedia("The uploaded image could not be decoded.") from None


def _video_frames(video_bytes: bytes, filename: str) -> list[Any]:
    if Path(filename).suffix.lower() not in VIDEO_EXTENSIONS:
        raise InvalidMedia("Video uploads must use MP4, MOV, or AVI.")
    try:
        import cv2
        from PIL import Image
    except ImportError as error:
        raise DeepfakeUnavailable(
            "Install requirements-deepfake.txt to enable video frame decoding."
        ) from error

    max_frames = max(1, min(settings.DEEPFAKE_VIDEO_MAX_FRAMES, 24))
    temporary_path: str | None = None
    capture = None
    try:
        with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix.lower(), delete=False) as temporary:
            temporary.write(video_bytes)
            temporary_path = temporary.name
        capture = cv2.VideoCapture(temporary_path)
        if not capture.isOpened():
            raise InvalidMedia("The uploaded video could not be decoded.")
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if frame_count <= 0:
            raise InvalidMedia("The video does not contain readable frames.")
        sample_count = min(max_frames, frame_count)
        indexes = sorted({
            round(index * (frame_count - 1) / max(sample_count - 1, 1))
            for index in range(sample_count)
        })
        frames = []
        for index in indexes:
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = capture.read()
            if ok and frame is not None:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frames.append(Image.fromarray(rgb))
        if not frames:
            raise InvalidMedia("The uploaded video did not yield any readable frames.")
        return frames
    except InvalidMedia:
        raise
    except Exception as error:
        logger.exception("Could not decode uploaded video (%s)", type(error).__name__)
        raise InvalidMedia("The uploaded video could not be decoded.") from None
    finally:
        if capture is not None:
            capture.release()
        if temporary_path is not None:
            Path(temporary_path).unlink(missing_ok=True)


def analyze_media(filename: str, content_type: str, media_bytes: bytes) -> dict[str, Any]:
    max_bytes = max(1, settings.DEEPFAKE_MAX_UPLOAD_MB) * 1024 * 1024
    if not media_bytes or len(media_bytes) > max_bytes:
        raise InvalidMedia(f"Upload must contain data and be no larger than {settings.DEEPFAKE_MAX_UPLOAD_MB} MB.")

    media_type = content_type.lower().split(";", 1)[0].strip()
    if media_type in IMAGE_TYPES:
        images = [_decode_image(media_bytes)]
        kind = "image"
    elif media_type in VIDEO_TYPES:
        images = _video_frames(media_bytes, filename)
        kind = "video"
    else:
        raise InvalidMedia("Use a JPEG, PNG, or WebP image, or an MP4, MOV, or AVI video.")

    torch, processor, model, fake_index, real_index = _load_runtime()
    started = time.perf_counter()
    scores = []
    device = next(model.parameters()).device
    for image in images:
        inputs = processor(images=image, return_tensors="pt")
        inputs = {key: value.to(device) for key, value in inputs.items()}
        with torch.inference_mode():
            logits = model(**inputs).logits
        scores.append(float(logits.softmax(dim=-1)[0, fake_index].item()))

    fake_score = sum(scores) / len(scores)
    class_index = fake_index if fake_score >= 0.5 else real_index
    label = str(model.config.id2label[class_index])
    return {
        "filename": Path(filename).name[:255] or "upload",
        "media_type": kind,
        "classification": label,
        "deepfake_score": round(fake_score * 100, 2),
        "confidence": round(max(fake_score, 1 - fake_score) * 100, 2),
        "frames_processed": len(scores),
        "inference_ms": round((time.perf_counter() - started) * 1000),
        "model_id": settings.DEEPFAKE_MODEL_ID,
        "method": "single-image" if kind == "image" else "mean of sampled frame scores",
        "limitations": (
            "Model score is not calibrated proof. It may fail on unseen generators, "
            "non-face images, compression, or distribution shifts. Video scoring samples "
            "frames and does not analyze temporal or audio artifacts."
        ),
    }


def preload_model() -> None:
    _load_runtime()


if __name__ == "__main__":
    preload_model()
    print(f"Loaded {settings.DEEPFAKE_MODEL_ID} at revision {settings.DEEPFAKE_MODEL_REVISION}.")
