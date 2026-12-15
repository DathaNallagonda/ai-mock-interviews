import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import av
import mediapipe as mp
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

from mockint.body import face_features, pose_features
from mockint.config import CACHE_DIR

MODELS = {
    "pose": "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task",
    "face": "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task",
}


def ensure_models(folder: Path | None = None) -> dict[str, Path]:
    folder = folder or CACHE_DIR / "models"
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, url in MODELS.items():
        path = folder / url.rsplit("/", 1)[-1]
        if not path.exists():
            tmp = path.with_suffix(".part")
            urllib.request.urlretrieve(url, tmp)
            tmp.replace(path)
        paths[name] = path
    return paths


class BodyTracker:
    def __init__(self, sample_every: float = 0.2):
        paths = ensure_models()
        self.pose = vision.PoseLandmarker.create_from_options(
            vision.PoseLandmarkerOptions(
                base_options=mp_tasks.BaseOptions(model_asset_path=str(paths["pose"])),
                running_mode=vision.RunningMode.VIDEO,
            )
        )
        self.face = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=mp_tasks.BaseOptions(model_asset_path=str(paths["face"])),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,
            )
        )
        self.sample_every = sample_every
        self.lock = threading.Lock()
        self.samples: list[dict[str, Any]] = []
        self.t0 = time.monotonic()
        self.last = 0.0
        self.last_ts_ms = 0
        self.mark_key: str | None = None

    def mark(self, key: str) -> None:
        with self.lock:
            if key != self.mark_key:
                self.mark_key = key
                self.samples = []
                self.t0 = time.monotonic()

    def collect(self) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.samples)

    def analyze_frame(self, rgb, now: float) -> dict[str, Any]:
        ts_ms = max(int(now * 1000), self.last_ts_ms + 1)
        self.last_ts_ms = ts_ms
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        pose_result = self.pose.detect_for_video(image, ts_ms)
        face_result = self.face.detect_for_video(image, ts_ms)
        return {
            "pose": pose_features(pose_result.pose_landmarks[0]) if pose_result.pose_landmarks else None,
            "face": face_features(face_result.face_landmarks[0]) if face_result.face_landmarks else None,
        }

    def __call__(self, frame: av.VideoFrame) -> av.VideoFrame:
        now = time.monotonic()
        if now - self.last >= self.sample_every:
            self.last = now
            try:
                sample = self.analyze_frame(frame.to_ndarray(format="rgb24"), now)
            except Exception:
                sample = {"pose": None, "face": None}
            with self.lock:
                sample["t"] = round(now - self.t0, 2)
                self.samples.append(sample)
        return frame
