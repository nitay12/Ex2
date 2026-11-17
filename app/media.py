"""Background media preprocessing with ffmpeg-python and >25 MB Whisper chunking."""
from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path
from typing import Callable, Protocol

from .adapters.llm import AdapterError

# Whisper API 25 MB limit (split strictly ONLY when compressed MP3 exceeds this).
WHISPER_MAX_BYTES = 25 * 1024 * 1024
CHUNK_TARGET_BYTES = 22 * 1024 * 1024


class MediaProcessor(Protocol):
    def transcribe_recording(self, src_path: Path, transcribe_fn: Callable[[Path], dict]) -> dict:
        """Extract/compress audio from video or audio and transcribe (splitting ONLY if > 25 MB)."""


class PassthroughMediaProcessor:
    """Used in unit tests that pass lightweight fake media bytes directly."""

    def transcribe_recording(self, src_path: Path, transcribe_fn: Callable[[Path], dict]) -> dict:
        return transcribe_fn(src_path)


def needs_chunking(audio_path: Path, threshold_bytes: int = WHISPER_MAX_BYTES) -> bool:
    """Return True strictly when audio_path size is larger than 25 MB."""
    return audio_path.stat().st_size > threshold_bytes


def unify_transcripts(parts: list[tuple[dict, float]]) -> dict:
    """Combine chunk transcripts into one full text with shifted segment timestamps."""
    texts: list[str] = []
    segments: list[dict] = []
    for result, offset_s in parts:
        txt = str(result.get("text") or "").strip()
        if txt:
            texts.append(txt)
        for seg in result.get("segments") or []:
            seg_text = str(seg.get("text") or "").strip()
            if not seg_text:
                continue
            segments.append({
                "start": round(float(seg.get("start", 0)) + offset_s, 3),
                "end": round(float(seg.get("end", 0)) + offset_s, 3),
                "text": seg_text,
            })
    segments.sort(key=lambda s: s["start"])
    return {"text": " ".join(texts).strip(), "segments": segments}


def _import_ffmpeg():
    try:
        import ffmpeg  # type: ignore
        return ffmpeg
    except ImportError as exc:
        raise AdapterError("ffmpeg-python is not installed") from exc


def _run_ffmpeg_compress(ffmpeg, src_path: Path, out_mp3: Path) -> None:
    try:
        (
            ffmpeg
            .input(str(src_path))
            .output(str(out_mp3), vn=None, acodec="libmp3lame", ac=1, ar=16000, audio_bitrate="32k")
            .overwrite_output()
            .run(capture_stdout=True, capture_stderr=True)
        )
    except FileNotFoundError as exc:
        raise AdapterError("ffmpeg binary is not installed on the server PATH") from exc
    except Exception as exc:
        detail = getattr(exc, "stderr", b"")
        msg = detail.decode("utf-8", errors="ignore")[-400:] if isinstance(detail, (bytes, bytearray)) else str(exc)
        raise AdapterError(f"ffmpeg audio extraction failed: {msg}") from exc


def _probe_duration(ffmpeg, audio_path: Path) -> float:
    try:
        info = ffmpeg.probe(str(audio_path))
        fmt = info.get("format") or {}
        if fmt.get("duration") is not None:
            return max(0.0, float(fmt["duration"]))
        for stream in info.get("streams") or []:
            if stream.get("duration") is not None:
                return max(0.0, float(stream["duration"]))
    except FileNotFoundError as exc:
        raise AdapterError("ffprobe binary is not installed on the server PATH") from exc
    except Exception as exc:
        raise AdapterError(f"ffprobe failed: {exc}") from exc
    return 0.0


def split_audio_chunks(ffmpeg, mp3_path: Path, chunk_dir: Path,
                       target_bytes: int = CHUNK_TARGET_BYTES) -> list[tuple[Path, float]]:
    """Split a compressed MP3 larger than 25 MB into sequential chunks <= target_bytes."""
    total_bytes = mp3_path.stat().st_size
    duration_s = _probe_duration(ffmpeg, mp3_path)
    if duration_s <= 0:
        raise AdapterError("cannot split audio: unknown duration from ffprobe")
    n_chunks = max(2, math.ceil(total_bytes / max(1, target_bytes)))
    chunk_len = duration_s / n_chunks
    chunks: list[tuple[Path, float]] = []
    for idx in range(n_chunks):
        start_s = idx * chunk_len
        out_chunk = chunk_dir / f"chunk_{idx:03d}.mp3"
        kwargs = {"ss": start_s, "acodec": "copy"}
        if idx < n_chunks - 1:
            kwargs["t"] = chunk_len
        try:
            (
                ffmpeg
                .input(str(mp3_path))
                .output(str(out_chunk), **kwargs)
                .overwrite_output()
                .run(capture_stdout=True, capture_stderr=True)
            )
        except Exception as exc:
            raise AdapterError(f"ffmpeg chunk split failed at part {idx}: {exc}") from exc
        if out_chunk.exists() and out_chunk.stat().st_size > 0:
            chunks.append((out_chunk, start_s))
    return chunks


class FFmpegMediaProcessor:
    """Extracts audio from uploaded video, compresses to lightweight MP3,
    and splits into chunks ONLY if the resulting MP3 exceeds 25 MB."""

    def __init__(self, threshold_bytes: int = WHISPER_MAX_BYTES,
                 chunk_target_bytes: int = CHUNK_TARGET_BYTES):
        self.threshold_bytes = threshold_bytes
        self.chunk_target_bytes = chunk_target_bytes

    def transcribe_recording(self, src_path: Path, transcribe_fn: Callable[[Path], dict]) -> dict:
        ffmpeg = _import_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="nochach_media_") as tmp:
            work = Path(tmp)
            compressed = work / "audio.mp3"
            _run_ffmpeg_compress(ffmpeg, src_path, compressed)

            # CRITICAL REQUIREMENT: ONLY chunk if compressed MP3 > 25 MB.
            if not needs_chunking(compressed, self.threshold_bytes):
                return transcribe_fn(compressed)

            chunk_dir = work / "chunks"
            chunk_dir.mkdir(parents=True, exist_ok=True)
            chunks = split_audio_chunks(ffmpeg, compressed, chunk_dir, self.chunk_target_bytes)
            results: list[tuple[dict, float]] = []
            for chunk_path, offset_s in chunks:
                res = transcribe_fn(chunk_path)
                results.append((res, offset_s))
            shutil.rmtree(chunk_dir, ignore_errors=True)
            return unify_transcripts(results)
