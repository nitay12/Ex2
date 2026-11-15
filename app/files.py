"""Uploads: saving files safely and extracting text from PDFs."""
from __future__ import annotations

import io
import re
import shutil
from pathlib import Path

from fastapi import HTTPException, UploadFile


def save_upload(upload: UploadFile, dest: Path, max_mb: int) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    limit = max_mb * 1024 * 1024
    size = 0
    tmp = dest.with_suffix(dest.suffix + ".part")
    with open(tmp, "wb") as out:
        while True:
            chunk = upload.file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                out.close()
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, f"file larger than {max_mb} MB")
            out.write(chunk)
    shutil.move(str(tmp), str(dest))
    return size


def read_pdf_upload(upload: UploadFile, max_mb: int) -> bytes:
    data = upload.file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(413, f"file larger than {max_mb} MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(422, "file must be a PDF")
    return data


def pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    except Exception:
        return ""


def safe_ext(filename: str | None, default: str) -> str:
    ext = Path(filename or "").suffix.lower()
    return ext if re.fullmatch(r"\.[a-z0-9]{1,5}", ext or "") else default
