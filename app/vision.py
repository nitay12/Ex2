"""Privacy-first classroom headcount using generic YOLO person detection (no facial recognition)."""
from __future__ import annotations

import base64
import threading
from typing import Protocol


class DetectorError(Exception):
    """Raised when image decoding or YOLO inference fails."""


class PersonDetector(Protocol):
    def count_people(self, image_bytes: bytes) -> dict:
        """Detect generic 'person' bounding boxes (COCO class 0) and return count stats + annotated preview."""


def _encode_annotated_preview(cv2, img, raw_boxes) -> str | None:
    """Draw numbered green bounding boxes (no facial recognition) and encode as JPEG data URL."""
    xyxy_attr = getattr(raw_boxes, "xyxy", None)
    if xyxy_attr is None:
        return None
    try:
        coords = xyxy_attr.tolist() if hasattr(xyxy_attr, "tolist") else list(xyxy_attr)
    except Exception:
        return None

    vis = img.copy()
    h, w = vis.shape[:2]
    # Sort top-to-bottom in row bands (~8% of image height), then right-to-left
    band_h = max(24, h // 12)
    ordered = sorted(coords, key=lambda b: (int(b[1]) // band_h, -int(b[0])))

    thickness = max(2, min(4, w // 500))
    font_scale = max(0.48, min(0.85, w / 2200.0))
    for idx, box in enumerate(ordered, start=1):
        x1, y1, x2, y2 = (int(round(v)) for v in box[:4])
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w - 1, x2), min(h - 1, y2)
        cv2.rectangle(vis, (x1, y1), (x2, y2), (34, 197, 94), thickness)
        label = str(idx)
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 2)
        tag_y1 = max(0, y1 - th - 10)
        tag_y2 = tag_y1 + th + 10
        tag_x2 = min(w - 1, x1 + tw + 12)
        cv2.rectangle(vis, (x1, tag_y1), (tag_x2, tag_y2), (22, 163, 74), -1)
        cv2.putText(
            vis, label, (x1 + 6, tag_y2 - 5),
            cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 255), 2, cv2.LINE_AA,
        )

    max_w = 1280
    if w > max_w:
        scale = max_w / float(w)
        vis = cv2.resize(vis, (max_w, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)

    ok, encoded = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if not ok:
        return None
    b64 = base64.b64encode(encoded.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


class YOLOPersonDetector:
    """Lazy-loads YOLOv8 Nano (yolov8n.pt) at up to 1920px (never above the photo's own size)
    for full lecture halls and counts generic COCO class 0 ('person') boxes without facial recognition."""

    def __init__(self, weights: str = "yolov8n.pt", conf: float = 0.25, imgsz: int = 1920):
        self.weights = weights
        self.conf = conf
        self.imgsz = imgsz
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

    def _imgsz_for(self, img) -> int:
        """Inference size: up to ``self.imgsz`` for big hall photos, but never
        larger than the photo itself. Upscaling a small photo to 1920 px makes
        YOLO draw a second box over parts of the same person (a 4-person photo
        counted 6). Rounded up to a multiple of 32, as YOLO needs."""
        longest = max(img.shape[:2])
        return max(320, min(self.imgsz, -(-longest // 32) * 32))

    def warm_up(self) -> None:
        """Load the model and run one tiny prediction so the lecturer's first
        photo doesn't wait for PyTorch start-up (about a minute on CPU)."""
        try:
            import numpy as np
            self._get_model().predict(np.zeros((64, 64, 3), dtype=np.uint8), classes=[0], verbose=False)
        except Exception:
            pass  # the real request reports the error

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
            try:
                results = model.predict(
                    img, classes=[0], imgsz=self._imgsz_for(img), conf=self.conf, iou=0.45, verbose=False,
                )
            except TypeError:
                results = model.predict(img, classes=[0], conf=self.conf, verbose=False)
        except Exception as exc:
            raise DetectorError(f"YOLO prediction failed: {exc}") from exc

        if not results or results[0].boxes is None:
            return {"count": 0, "confidence_avg": None, "model": self.weights, "annotated_image": None}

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

        annotated = _encode_annotated_preview(cv2, img, boxes)
        return {
            "count": count,
            "confidence_avg": conf_avg,
            "model": self.weights,
            "annotated_image": annotated,
        }
