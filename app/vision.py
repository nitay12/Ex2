"""Privacy-first classroom headcount using generic YOLO person detection (no facial recognition)."""
from __future__ import annotations

import threading
from typing import Protocol


class DetectorError(Exception):
    """Raised when image decoding or YOLO inference fails."""


class PersonDetector(Protocol):
    def count_people(self, image_bytes: bytes) -> dict:
        """Detect generic 'person' bounding boxes (COCO class 0) and return count stats."""


class YOLOPersonDetector:
    """Lazy-loads YOLOv8 Nano (yolov8n.pt auto-downloads on first run) and counts class 0 ('person')."""

    def __init__(self, weights: str = "yolov8n.pt", conf: float = 0.25):
        self.weights = weights
        self.conf = conf
        self._model = None
        self._lock = threading.Lock()

    def _get_model(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                try:
                    from ultralytics import YOLO
                    self._model = YOLO(self.weights)
                except Exception as exc:
                    raise DetectorError(f"failed to load YOLO model ({self.weights}): {exc}") from exc
        return self._model

    def count_people(self, image_bytes: bytes) -> dict:
        try:
            import cv2
            import numpy as np
        except ImportError as exc:
            raise DetectorError("opencv-python-headless / numpy not installed") from exc

        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise DetectorError("could not decode uploaded image")

        model = self._get_model()
        try:
            results = model.predict(img, classes=[0], conf=self.conf, verbose=False)
        except Exception as exc:
            raise DetectorError(f"YOLO prediction failed: {exc}") from exc

        if not results or results[0].boxes is None:
            return {"count": 0, "confidence_avg": None, "model": self.weights}

        boxes = results[0].boxes
        count = len(boxes)
        conf_avg = None
        raw_conf = getattr(boxes, "conf", None)
        if count and raw_conf is not None:
            try:
                confs = raw_conf.tolist() if hasattr(raw_conf, "tolist") else list(raw_conf)
                if confs:
                    conf_avg = round(sum(float(c) for c in confs) / len(confs), 3)
            except Exception:
                conf_avg = None
        return {"count": count, "confidence_avg": conf_avg, "model": self.weights}
