"""Uploads: saving media, extracting text from PDFs, and running OCR on scans/images."""
from __future__ import annotations

import io
import re
import shutil
from pathlib import Path
from typing import Callable

from fastapi import HTTPException, UploadFile

IMAGE_SIGS: list[tuple[bytes, str, str]] = [
    (b"\x89PNG\r\n\x1a\n", ".png", "image/png"),
    (b"\xff\xd8\xff", ".jpg", "image/jpeg"),
    (b"BM", ".bmp", "image/bmp"),
    (b"II*\x00", ".tif", "image/tiff"),
    (b"MM\x00*", ".tif", "image/tiff"),
]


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


def _detect_image(data: bytes) -> tuple[str, str] | None:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    for magic, ext, mime in IMAGE_SIGS:
        if data.startswith(magic):
            return ext, mime
    return None


def read_image_upload(upload: UploadFile, max_mb: int) -> tuple[bytes, str, str]:
    """Read an image upload (PNG, JPG, WEBP, BMP, TIFF) with size and magic-byte validation."""
    data = upload.file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(413, f"file larger than {max_mb} MB")
    detected = _detect_image(data)
    if not detected:
        raise HTTPException(422, "file must be an image (PNG, JPG, WEBP, BMP, TIFF)")
    return data, detected[0], detected[1]


def read_assignment_upload(upload: UploadFile, max_mb: int) -> tuple[bytes, str, str]:
    """Read a homework PDF or image assignment upload (PDF, PNG, JPG, WEBP, BMP, TIFF)."""
    data = upload.file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(413, f"file larger than {max_mb} MB")
    if data.startswith(b"%PDF"):
        return data, ".pdf", "application/pdf"
    detected = _detect_image(data)
    if detected:
        return data, detected[0], detected[1]
    raise HTTPException(422, "file must be a PDF or image (PNG, JPG, WEBP, BMP, TIFF)")


def pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    except Exception:
        return ""


def tesseract_ocr(img) -> str:
    """Run pytesseract OCR on a PIL Image, preferring Hebrew + English."""
    try:
        import pytesseract
    except ImportError:
        return ""
    try:
        return (pytesseract.image_to_string(img, lang="heb+eng") or "").strip()
    except Exception:
        try:
            return (pytesseract.image_to_string(img) or "").strip()
        except Exception:
            return ""


def _render_pdf_images(data: bytes) -> list:
    try:
        import fitz  # PyMuPDF
        from PIL import Image
    except ImportError:
        return []
    images = []
    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            matrix = fitz.Matrix(2.0, 2.0)
            for page in doc:
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                images.append(img)
    except Exception:
        return []
    return images


def extract_assignment_text(
    data: bytes,
    mime_type: str = "application/pdf",
    ocr_fn: Callable | None = None,
) -> str:
    """Extract text from digital PDFs via pypdf, and fall back to pytesseract OCR
    for scanned PDFs or image submissions."""
    ocr = ocr_fn or tesseract_ocr
    if mime_type == "application/pdf":
        text = pdf_text(data)
        if len(text.strip()) >= 20:
            return text
        pages = _render_pdf_images(data)
        ocr_parts = [part.strip() for img in pages if (part := ocr(img))]
        ocr_text = "\n\n".join(ocr_parts).strip()
        return ocr_text if len(ocr_text) > len(text) else text

    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        return ""
    return (ocr(img) or "").strip()


def safe_ext(filename: str | None, default: str) -> str:
    ext = Path(filename or "").suffix.lower()
    return ext if re.fullmatch(r"\.[a-z0-9]{1,5}", ext or "") else default
