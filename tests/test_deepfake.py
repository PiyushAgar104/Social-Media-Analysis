import asyncio
import io
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.datastructures import Headers, UploadFile

from backend.database import Base
from backend.deepfake import InvalidMedia, analyze_media
from backend.main import analyze_upload, deepfake_history


class DeepfakeTests(unittest.TestCase):
    def test_empty_and_oversized_uploads_are_rejected_before_model_loading(self):
        with patch("backend.deepfake.settings.DEEPFAKE_MAX_UPLOAD_MB", 1), patch(
            "backend.deepfake._load_runtime", side_effect=AssertionError("model should not load")
        ):
            with self.assertRaises(InvalidMedia):
                analyze_media("image.png", "image/png", b"")
            with self.assertRaises(InvalidMedia):
                analyze_media("image.png", "image/png", b"x" * (1024 * 1024 + 1))

    def test_unsupported_content_type_is_rejected(self):
        with patch("backend.deepfake._load_runtime", side_effect=AssertionError("model should not load")):
            with self.assertRaisesRegex(InvalidMedia, "Use a JPEG"):
                analyze_media("image.gif", "image/gif", b"content")

    def test_corrupt_image_is_rejected_before_model_loading(self):
        with patch("backend.deepfake._load_runtime", side_effect=AssertionError("model should not load")):
            with self.assertRaisesRegex(InvalidMedia, "could not be decoded"):
                analyze_media("image.png", "image/png", b"not an image")

    def test_invalid_video_extension_is_rejected(self):
        with patch("backend.deepfake._load_runtime", side_effect=AssertionError("model should not load")):
            with self.assertRaisesRegex(InvalidMedia, "MP4, MOV, or AVI"):
                analyze_media("clip.jpg", "video/mp4", b"video")

    def test_analysis_is_persisted_and_returned_in_history(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)

        def session_factory():
            return Session(engine)

        inference_result = {
            "filename": "sample.png",
            "media_type": "image",
            "classification": "REAL",
            "deepfake_score": 12.5,
            "confidence": 87.5,
            "frames_processed": 1,
            "inference_ms": 42,
            "model_id": "test/model",
            "method": "single-image",
            "limitations": "Uncalibrated test score.",
        }
        upload = UploadFile(
            filename="sample.png",
            file=io.BytesIO(b"image bytes"),
            headers=Headers({"content-type": "image/png"}),
        )
        try:
            with patch("backend.main.SessionLocal", side_effect=session_factory), patch(
                "backend.main.analyze_media", return_value=inference_result
            ):
                result = asyncio.run(analyze_upload(upload))
                history = deepfake_history(limit=20)

            self.assertEqual(result["detection_id"], 1)
            self.assertEqual(history["detections"][0]["id"], 1)
            self.assertEqual(history["detections"][0]["filename"], "sample.png")
            self.assertEqual(history["detections"][0]["deepfake_score"], 12.5)
        finally:
            engine.dispose()

    def test_invalid_media_maps_to_client_error(self):
        upload = UploadFile(
            filename="bad.png",
            file=io.BytesIO(b"bad"),
            headers=Headers({"content-type": "image/png"}),
        )
        with patch("backend.main.analyze_media", side_effect=InvalidMedia("bad image")):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(analyze_upload(upload))
        self.assertEqual(raised.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
