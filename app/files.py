"""Uploads: saving media, extracting text from PDFs, and running OCR on scans/images."""
from __future__ import annotations

import csv
import io
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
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


def pptx_text(data: bytes) -> str:
    """Extract text from a PowerPoint .pptx archive in slide order."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            if "ppt/presentation.xml" not in names:
                raise HTTPException(422, "slides file must be a PDF or PPTX")
            slide_files = []
            for name in names:
                m = re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name)
                if m:
                    slide_files.append((int(m.group(1)), name))
            slide_files.sort()
            slides_out: list[str] = []
            for idx, name in slide_files:
                root = ET.fromstring(zf.read(name))
                lines: list[str] = []
                for para in root.iter():
                    if para.tag.endswith("}p") or para.tag == "p":
                        runs = [el.text for el in para.iter() if (el.tag.endswith("}t") or el.tag == "t") and el.text]
                        line = "".join(runs).strip()
                        if line:
                            lines.append(line)
                if lines:
                    slides_out.append(f"[שקף {idx}]\n" + "\n".join(lines))
            return "\n\n".join(slides_out).strip()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, f"invalid PPTX presentation: {exc}") from exc


def read_slides_upload(
    upload: UploadFile,
    max_mb: int,
    ocr_fn: Callable | None = None,
) -> tuple[bytes, str, str]:
    """Read lecture slides (.pdf or .pptx) and extract text (with OCR fallback for scanned PDFs)."""
    data = upload.file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(413, f"file larger than {max_mb} MB")
    if data.startswith(b"%PDF"):
        text = extract_assignment_text(data, "application/pdf", ocr_fn)
        return data, ".pdf", text
    if data.startswith(b"PK\x03\x04"):
        text = pptx_text(data)
        return data, ".pptx", text
    raise HTTPException(422, "slides file must be a PDF or PPTX")


def safe_ext(filename: str | None, default: str) -> str:
    ext = Path(filename or "").suffix.lower()
    return ext if re.fullmatch(r"\.[a-z0-9]{1,5}", ext or "") else default


_ID_HEADERS = {
    "id", "student id", "student_id", "studentid", "tz", "teudat zehut", "id number",
    'ת"ז', "ת״ז", "תז", "תעודת זהות", "מספר זהות", "מס' זהות",
}
_NAME_HEADERS = {"name", "full name", "full_name", "student", "student name", "שם", "שם מלא", "סטודנט", "שם הסטודנט"}
_FIRST_HEADERS = {"first name", "first_name", "fname", "given name", "שם פרטי", "פרטי"}
_LAST_HEADERS = {"last name", "last_name", "surname", "lname", "family name", "שם משפחה", "משפחה"}


def _decode_csv_text(data: bytes) -> str:
    if b"\x00" in data:
        raise HTTPException(422, "upload a valid CSV or XLSX roster file")
    for enc in ("utf-8-sig", "utf-8", "cp1255", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise HTTPException(422, "could not decode CSV text")


def _extract_spreadsheet_rows(data: bytes, filename: str | None) -> list[list[str]]:
    ext = safe_ext(filename, "")
    if ext in (".xlsx", ".xlsm") or data.startswith(b"PK\x03\x04"):
        try:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            ws = wb.active
            rows = [[str(c).strip() if c is not None else "" for c in row] for row in ws.iter_rows(values_only=True)]
            wb.close()
            return [r for r in rows if any(cell for cell in r)]
        except Exception as exc:
            raise HTTPException(422, f"invalid Excel workbook: {exc}") from exc

    if ext and ext not in (".csv", ".tsv", ".txt"):
        raise HTTPException(422, "roster file must be CSV or XLSX")
    if data.startswith(b"%PDF") or _detect_image(data) is not None:
        raise HTTPException(422, "roster file must be CSV or XLSX")

    text = _decode_csv_text(data)
    sample = "\n".join(text.splitlines()[:5])
    delimiter = ","
    for cand in ("\t", ";", ","):
        if cand in sample:
            delimiter = cand
            if cand != ",":
                break
    return [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in row)]


def parse_roster_upload(upload: UploadFile, normalize_id_fn: Callable[[str], str | None], max_mb: int = 10) -> list[dict]:
    """Parse a CSV or XLSX student roster into deduplicated [{student_id, name}] rows."""
    data = upload.file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(413, f"file larger than {max_mb} MB")
    rows = _extract_spreadsheet_rows(data, upload.filename)
    if not rows:
        raise HTTPException(422, "roster file is empty")

    headers = [" ".join(h.strip().lower().split()) for h in rows[0]]
    id_col = next((i for i, h in enumerate(headers) if h in _ID_HEADERS), None)
    name_col = next((i for i, h in enumerate(headers) if h in _NAME_HEADERS), None)
    first_col = next((i for i, h in enumerate(headers) if h in _FIRST_HEADERS), None)
    last_col = next((i for i, h in enumerate(headers) if h in _LAST_HEADERS), None)
    has_header = any(col is not None for col in (id_col, name_col, first_col, last_col))
    data_rows = rows[1:] if has_header else rows

    seen: set[str] = set()
    out: list[dict] = []
    for row in data_rows:
        sid = ""
        name = ""
        if has_header:
            if id_col is not None and id_col < len(row):
                sid = normalize_id_fn(row[id_col]) or ""
            if name_col is not None and name_col < len(row):
                name = " ".join(row[name_col].split())
            elif first_col is not None or last_col is not None:
                f_part = row[first_col] if first_col is not None and first_col < len(row) else ""
                l_part = row[last_col] if last_col is not None and last_col < len(row) else ""
                name = " ".join(f"{f_part} {l_part}".split())
        else:
            non_empty = [c for c in row if c]
            if len(non_empty) >= 2:
                if (id0 := normalize_id_fn(non_empty[0])) is not None:
                    sid, name = id0, " ".join(non_empty[1].split())
                elif (id1 := normalize_id_fn(non_empty[1])) is not None:
                    name, sid = " ".join(non_empty[0].split()), id1
                else:
                    name = " ".join(non_empty[0].split())
            elif len(non_empty) == 1:
                if normalize_id_fn(non_empty[0]) is None:
                    name = " ".join(non_empty[0].split())

        if not (2 <= len(name) <= 80):
            continue
        key = sid or name.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"student_id": sid, "name": name[:80]})

    if not out:
        raise HTTPException(422, "no valid student rows found in roster file")
    return out
