"""Transcription adapter.

The real implementation uses any OpenAI-compatible ``/audio/transcriptions``
endpoint (OpenAI Whisper, Groq whisper-large-v3, ...) with ``verbose_json`` so
we get timed segments. Which service is used is decided after a real Hebrew
test; swapping means writing one class with ``transcribe``.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

import httpx

from .llm import AdapterError


class Transcriber(Protocol):
    def transcribe(self, path: Path) -> dict:
        """-> {"text": str, "segments": [{"start": float, "end": float, "text": str}]}"""


class NullTranscriber:
    def transcribe(self, path: Path) -> dict:
        raise AdapterError("Transcription not configured (set NOCHACH_STT_API_KEY)")


class OpenAICompatibleTranscriber:
    def __init__(self, api_key: str, base_url: str, model: str, language: str = "he"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.language = language

    @classmethod
    def from_env(cls) -> "OpenAICompatibleTranscriber | NullTranscriber":
        key = os.environ.get("NOCHACH_STT_API_KEY", "")
        if not key:
            return NullTranscriber()
        return cls(
            api_key=key,
            base_url=os.environ.get("NOCHACH_STT_BASE_URL", "https://api.openai.com/v1"),
            model=os.environ.get("NOCHACH_STT_MODEL", "whisper-1"),
        )

    @classmethod
    def from_settings(cls, settings) -> "OpenAICompatibleTranscriber | NullTranscriber":
        from ..config import read_ai_config
        cfg = read_ai_config(settings)
        key = (cfg.get("stt_api_key") or os.environ.get("NOCHACH_STT_API_KEY", "")).strip()
        if not key:
            return NullTranscriber()
        base_url = (cfg.get("stt_base_url") or os.environ.get(
            "NOCHACH_STT_BASE_URL", "https://api.openai.com/v1")).strip()
        model = (cfg.get("stt_model") or os.environ.get("NOCHACH_STT_MODEL", "whisper-1")).strip()
        return cls(api_key=key, base_url=base_url, model=model)

    def transcribe(self, path: Path) -> dict:
        try:
            with open(path, "rb") as fh:
                r = httpx.post(
                    f"{self.base_url}/audio/transcriptions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    data={"model": self.model, "language": self.language,
                          "response_format": "verbose_json"},
                    files={"file": (Path(path).name, fh)},
                    timeout=900,
                )
            r.raise_for_status()
            data = r.json()
            segments = [{"start": float(s.get("start", 0)), "end": float(s.get("end", 0)),
                         "text": str(s.get("text", "")).strip()}
                        for s in data.get("segments") or []]
            return {"text": data.get("text", ""), "segments": segments}
        except Exception as exc:
            raise AdapterError(str(exc)) from exc
