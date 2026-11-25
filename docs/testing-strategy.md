# Testing Strategy – נוכח (Nochach)

## 1. Philosophy & Test Seams
All behavior is verified through clean architectural seams so automated tests run fast, deterministically, and without requiring external API keys or network calls:
- **HTTP Seam (`TestClient`):** Every automated integration test exercises the real FastAPI app and SQLite database through its public HTTP API ([`tests/conftest.py`](../tests/conftest.py)).
- **Injectable Clock (`FakeClock`):** Deterministic simulation of TOTP 30 s rotation, 5 s grace periods, 15-minute attendance auto-close, 10-minute lateness threshold, and homework deadlines.
- **Injectable Adapters (`FakeLLM`, `FakeTranscriber`, `PassthroughMediaProcessor`, `ocr` callback):** Isolated testing of fallback behavior (`partial` status on failures) as well as explicit payload verification (e.g., anonymisation of peer submissions).

---

## 2. Test Layers

### Layer 1: Unit & Media/OCR Component Tests
- **FFmpeg Conditional Chunking (`tests/test_report.py`):**
  - `test_ffmpeg_under_25mb_does_not_chunk`: Uses a monkeypatched `ffmpeg` module writing a 10 MB compressed MP3; asserts `vn=None`, `acodec='libmp3lame'`, `ffmpeg.probe` call count == `0` (strictly NO splitting), and exactly 1 transcription call.
  - `test_ffmpeg_over_25mb_splits_chunks_and_unifies`: Produces a 26 MB compressed MP3 + 200 s duration probe; asserts split into sequential chunks, separate transcription calls per chunk, timestamp offset shifting (`+100.0s`), and unified output text.
- **OCR & Multi-Format Ingestion (`tests/test_homework.py`):**
  - `test_submission_supports_pdf_images_and_scanned_pdf_via_ocr`: Generates real `.png` via `Pillow` and empty-text rasterized `.pdf` via `PyMuPDF` (`fitz`), asserting both route through OCR and reject invalid archives (`.docx`) with HTTP `422`.

### Layer 2: HTTP Integration Suite (`pytest -v` — 90 tests)
- **Attendance, Annotated Photo Cross-Check & Band Switching (`tests/test_attendance.py`):** 25 tests covering Israeli ID check-digit validation, sound check-in, 30 s rotation, `late_code` grace/Wi-Fi suppression, `shared_device` detection, auto shift from `high` (18 kHz) to `low` (16 kHz) over `>40%` errors/flags, and YOLO `class 0` person counting with numbered green-box JPEG preview & `>20%` discrepancy alerts.
- **QR & Projector (`tests/test_qr_projector.py`):** 8 tests covering rotating QR redemption, single-use tickets, final 5-min QR, and strict projector isolation.
- **Participation & Offline Comments Backend (`tests/test_participation.py`):** 18 tests covering custom A–D poll options broadcast across rounds/projector, 1-min reaction deduplication, `>30%` topic confusion alert, private LLM clarification, and permanent cross-lesson comment access via `student_id` or token with `client_id` idempotency.
- **Reports, Slides AI Summary, Roster Import & Exports (`tests/test_report.py`, `tests/test_export.py`):** 19 tests (13 in `test_report.py`, 6 in `test_export.py`) verifying reaction timeline peaks, recording offsets, draft approvals, FFmpeg `<=25MB`/`>25MB` chunking, PDF & PPTX AI slides summarization and student publishing, runtime AI key setup & `.env` loading, CSV/XLSX class roster upload/clear, UTF-8 BOM CSV, and RTL multi-sheet XLSX export (including `absent` rows).
- **Homework Peer Comparison (`tests/test_homework.py`):** 11 tests verifying PDF/scanned-PDF/image OCR ingestion, `tesseract_ocr` fallback, `[הוסר]` anonymisation across peer submissions, numeric scores, class average/highest computation, competition rankings, `peer_comparison_paragraph` & `comparison_table`, lecturer edits/hide, and gated release.
- **Lifecycle, Demo Seeder & PWA Assets (`tests/test_lessons.py`):** 9 tests covering restart durability, auth, one-click full-classroom demo seeding (`/api/lecturer/demo-seed`), `/sw.js` (`Service-Worker-Allowed: /`), and `/static/offline.js`.

### Layer 3: Cross-Contract Static & Live Smoke Verification (`verify_app.py`)
Validates zero drift between frontend & backend before every completion:
1. Parses all `$(...)` ID accesses across `app/static/*.js` and verifies matching `id="..."` attributes in each corresponding HTML page.
2. Parses all `/api/...` route strings in frontend JS and compares against FastAPI `app.openapi()["paths"]`.
3. Boots a live `uvicorn` process and probes `/api/health` + served HTML pages.

### Layer 4: Manual Classroom & Browser DevTools Checklist ([`docs/manual-checklist.md`](manual-checklist.md))
- Real laptop speakers + Android/iPhone physical acoustic reception at HTTPS URL.
- Browser DevTools **Network -> Offline** mode validating Service Worker shell caching, IndexedDB comment persistence across reload, and automatic replay upon toggling Online.

---

## 3. Component & Class-Level Test Matrix (Mapping to `docs/architecture.md`)

| Component / Class | Test Seam & Location | Verified Behaviors |
|---|---|---|
| `Settings` (`app/config.py`) | `tests/conftest.py`, `tests/test_attendance.py` | Env parsing, `campus_networks` CIDR list, `trust_proxy`, upload caps, generated `lecturer_key.txt` |
| `Database` (`app/db.py`) | `tests/test_lessons.py` (`test_data_survives_restart`) | WAL mode, atomic `tx()`, `_migrate()` schema upgrades, restart persistence |
| `Ctx`, auth & helpers (`app/context.py`, `app/totp.py`) | `tests/test_lessons.py`, `tests/test_attendance.py`, `tests/test_participation.py` | `require_lecturer`, `require_token`, `normalize_student_id` check-digit, `on_campus_network`, TOTP windows |
| `FFmpegMediaProcessor`, `PassthroughMediaProcessor` (`app/media.py`) | `tests/test_report.py` (`test_ffmpeg_under_25mb_does_not_chunk`, `test_ffmpeg_over_25mb_splits_chunks_and_unifies`) | Video-to-MP3 compression (`32k`), strictly NO splitting at `<= 25 MB`, chunk splitting + shifted timestamp unification at `> 25 MB` |
| `OpenAICompatibleLLM`, `NullLLM`, `OpenAICompatibleTranscriber` (`app/adapters/`) | `FakeLLM`/`FakeTranscriber` in `test_report.py`, `test_homework.py`, `test_participation.py` | Partial degradation on `AdapterError`, JSON prompt structure for peer comparison + clarifications |
| `parse_roster_upload`, `match_lesson_roster`, `attendance_rows` (`app/files.py`, `app/live.py`, `app/routes/export.py`) | `tests/test_export.py` (`test_import_csv_roster_*`, `test_import_xlsx_roster_*`, `test_csv_export`, `test_xlsx_*`) | CSV (UTF-8-BOM/CP1255) & XLSX roster parsing, First+Last column aliases, 422 format check, `expected_count` sync, absent export rows |
| `read_assignment_upload`, `extract_assignment_text`, `tesseract_ocr` (`app/files.py`) | `tests/test_homework.py` (`test_submission_supports_pdf_images_and_scanned_pdf_via_ocr`, `test_tesseract_ocr_fallback_without_heb_pack`) | Magic-byte validation, `pypdf` digital text, `PyMuPDF` scan rasterization + OCR, `.png` OCR & `heb` fallback |
| `YOLOPersonDetector` (`app/vision.py`) | `tests/test_attendance.py` (`test_photo_count_*`, `test_yolo_person_detector_uses_class_0_no_facial_recognition`) | Generic COCO `class 0` counting (no face ID), `cv2.imdecode` image decode, `>20%` discrepancy flagging |
| Routers (`lessons`, `checkin`, `interact`, `report`, `homework`, `export`, `projector`) | Full `TestClient` suite (`90 passed`) | Every HTTP status/edge case including demo seeder, slides AI summary, runtime AI config, roster CSV/XLSX upload & clear, CSV BOM, RTL XLSX, annotated photo cross-check, custom poll options, ID-verified comments |
| `NochachOffline`, `/sw.js`, `AcousticTransmitter`/`Receiver` (`app/static/`) | `tests/test_lessons.py` (`/sw.js`, `/static/offline.js`), `verify_app.py`, `docs/manual-checklist.md` | HTTP serving + `Service-Worker-Allowed: /`, DOM ID + API route cross-check, offline DevTools & classroom audio checklist |
