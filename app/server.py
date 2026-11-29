"""Production entry point: ``uvicorn app.server:app``.

Prints the private lecturer link on start-up.
"""
from __future__ import annotations

import importlib.util
import logging
import threading

from .config import Settings, phone_reachable_base
from .main import create_app
from .vision import YOLOPersonDetector

settings = Settings.from_env()
app = create_app(settings)

# Load YOLO in the background so the first classroom photo doesn't wait ~1 min
# for PyTorch. Only here (the real server), never in tests that build the app.
_detector = app.state.ctx.detector
if isinstance(_detector, YOLOPersonDetector) and importlib.util.find_spec("ultralytics"):
    threading.Thread(target=_detector.warm_up, name="yolo-warm-up", daemon=True).start()

_log = logging.getLogger("uvicorn.error")
_base = settings.public_base_url or "http://localhost:8000"
_log.warning("Lecturer link (keep private): %s/lecturer?key=%s", _base, settings.lecturer_key)
if not settings.public_base_url:
    _lan = phone_reachable_base("http://localhost:8000")
    if "localhost" not in _lan:
        _log.warning("Phones on the same Wi-Fi: %s (start uvicorn with --host 0.0.0.0; "
                     "sound check-in also needs HTTPS)", _lan)
