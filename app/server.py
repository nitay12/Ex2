"""Production entry point: ``uvicorn app.server:app``.

Prints the private lecturer link on start-up.
"""
from __future__ import annotations

import logging

from .config import Settings
from .main import create_app

settings = Settings.from_env()
app = create_app(settings)

_base = settings.public_base_url or "http://localhost:8000"
logging.getLogger("uvicorn.error").warning(
    "Lecturer link (keep private): %s/lecturer?key=%s", _base, settings.lecturer_key)
