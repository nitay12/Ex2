# Software Requirements Specification (SRS) – נוכח (Nochach)

## 1. Introduction
This SRS specifies the functional and non-functional requirements for the **נוכח (Nochach)** classroom interaction web platform (`app/`). Domain vocabulary follows [`GLOSSARY.md`](../GLOSSARY.md).

### System Actors
- **Student:** Opens `/` on a smartphone browser without installation or account login.
- **Lecturer:** Opens private authenticated pages (`/lecturer`, `/lecturer/report`, `/lecturer/homework`, `/projector`) using `lecturer_key`.
- **External AI / System Services (Optional / Injectable):** OpenAI-compatible Chat Completions API (`LLM`), OpenAI-compatible `/audio/transcriptions` endpoint (`Transcriber`), `ffmpeg`/`ffprobe`, and `tesseract-ocr`.

---

## 2. Functional Requirements

### FR-1: Automatic Classroom Attendance & Spreadsheets
- **FR-1.1 Acoustic Check-in:** Lecturer laptop broadcasts a 30 s rotating 6-digit TOTP code (`totp.py`) via MFSK (`18 kHz` high band; auto-switching to `16 kHz` low band when `> 40%` of ≥ 5 sound attempts fail/flag). Student taps **"אני כאן"**, browser listens locally with `AnalyserNode` without recording, and submits code.
- **FR-1.2 Verification & Flags (Never Auto-Reject):** `late_code` flag added for previous-window codes arriving `> 5 s` after rotation unless client IP matches `NOCHACH_CAMPUS_NETWORKS`; `shared_device` flag added when one `device_id` checks in multiple IDs. Flags are displayed for inspection, never auto-rejected.
- **FR-1.3 QR Fallback & YOLO Classroom Headcount:** 5 s rotating QR on `/projector` toggled manually or enabled automatically 5 min before `planned_end`; scans exchange for a single-use 3-minute `qr_ticket`. In addition, the lecturer can upload a classroom photo (`POST /api/lecturer/lessons/{id}/attendance/photo-count`) to count generic `"person"` bounding boxes (`class ID 0`) via `YOLOPersonDetector` (`yolov8n.pt`, no facial recognition); if `|checked_in - people_count| / max(checked_in, people_count) > 20%`, a discrepancy warning is flagged on the dashboard. Browser webcam `getUserMedia` remains disabled (`Permissions-Policy: camera=()`).
- **FR-1.4 Online & Offline Spreadsheets & Roster Import (`export.py`, `files.py`):**
  - Lecturer can import a class student list (`CSV` or `XLSX`, supporting names-only or ID + name, UTF-8/CP1255) before or during a lesson (`POST /api/lecturer/lessons/{id}/roster`) to auto-update `expected_count`, display live present/missing student lists, and include `absent` rows in exported sheets.
  - Live online attendance table (`GET /api/lecturer/lessons/{id}/attendance`) showing Student ID, Name, Check-in time, Method, Late, Flags, and Signal dB.
  - Offline exports: UTF-8 BOM CSV per lesson (`.../attendance.csv`) and multi-sheet RTL Excel XLSX across all lessons (`/api/lecturer/attendance.xlsx`).

### FR-2: Real-Time & Offline Comments (`ADR-0003` Amended)
- **FR-2.1 Live & Past Comments:** Checked-in students may submit anonymous free-text comments during the lesson and indefinitely afterward. Feedback is **never locked** when subsequent lessons start (`comments_open` always `True`).
- **FR-2.2 Dual Comment Authorization:** `POST /api/lessons/{lesson_id}/comments` authorizes senders via **either** `X-Lesson-Token` matching `lesson_id` **or** `student_id` validated against `checkins` for that lesson. Stored `comments` rows contain no `student_id` or `token`.
- **FR-2.3 Client Offline Storage & Auto-Sync:** Student app registers `/sw.js` (caching shell assets and past lesson data) and stores offline comments in IndexedDB (`nochach_offline.comment_queue`) with a unique `client_id`. Pending comments automatically sync when connectivity returns (`online` event and Background Sync `nochach-sync-comments`), deduplicated server-side by `(lesson_id, client_id)`.

### FR-3: On-the-Spot KISS Polls with Custom Options
- **FR-3.1 Custom Answer Options:** Lecturer dashboard provides optional text inputs for options `A`, `B`, `C`, and `D` (`OpenPoll.options`, persisted in `polls.options_json`).
- **FR-3.2 Live Broadcast & Rounds:** Custom option texts are broadcast directly to student phones (`/api/student/live`), lecturer live poll panel, subsequent `"Ask again"` rounds, and `/projector/state` once revealed.

### FR-4: ML Class Video Summary (`media.py` + `report.py`)
- **FR-4.1 Background Audio Extraction & Compression:** Uploading a video/audio recording (`<= 200 MB`) triggers background `FFmpegMediaProcessor`: strips video (`vn`) and compresses audio into lightweight mono 16 kHz `32k` MP3 via `ffmpeg-python`.
- **FR-4.2 Conditional `> 25 MB` Chunking (Critical):**
  - If the compressed MP3 size is **`<= 25 MB` (`25 * 1024 * 1024` bytes)**: **no chunking occurs**; the single MP3 is sent directly to Whisper (`Transcriber.transcribe`).
  - **Only if `> 25 MB`**: `split_audio_chunks` probes duration (`ffmpeg.probe`) and splits the MP3 into chunks under `25 MB`, transcribes each chunk separately, and unifies text plus shifted segment timestamps (`unify_transcripts`).
- **FR-4.3 Lecture Report Generation:** Produces Hebrew LLM summary, suggested topic boundaries (if unpressed), reaction timeline with clickable recording peaks (`>= 15%`), draft answers for open questions, and focused summaries for topics `> 30%` confusion.

### FR-5: OCR & LLM Homework Review with Peer Comparison (`ADR-0005` Amended)
- **FR-5.1 Multi-Format Assignment Upload & OCR:** Exercises and submissions accept both PDFs and images (`.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tif`). Text is extracted via `pypdf` for digital PDFs (`>= 20` chars); scanned PDFs (`< 20` chars) are rasterized via `PyMuPDF` (`fitz`) and processed with `pytesseract` (`heb+eng`), while image files run directly through `pytesseract` OCR.
- **FR-5.2 Anonymisation & LLM Peer Comparison:** Before calling the LLM, `anonymize()` strips student IDs, 7–9 digit numbers, emails, and name components (`[הוסר]`). `review_submission()` passes the lecturer's solution and up to 5 anonymised peer submissions, requiring the LLM to output:
  - Numeric `score` (`0–100`)
  - Per-criterion `met` / `partial` / `missing` evaluation
  - Explicit `peer_comparison_paragraph` comparing the student to the class average and best solutions
  - Structured `comparison_table` (`aspect`, `student_solution`, `class_average`, `best_solution`)
- **FR-5.3 Ranking, Editing & Release:** Replaces generic `class_patterns` completely with `peer_stats` (`class_average`, `highest_score`, `lowest_score`, `total_reviewed`) and per-submission `rank` / `percentile`. Lecturer can edit scores/feedback or hide items before clicking Release.

---

## 3. Non-Functional Requirements
- **NFR-1 Simplicity & Zero-Build Deployment:** Pure FastAPI + SQLite (WAL) + static vanilla HTML/CSS/ES6 JS; single process Docker image with `ffmpeg` and `tesseract-ocr`.
- **NFR-2 Persistence & Idempotency:** All lessons, check-ins, polls, offline-synced comments (`client_id`), recordings, and homework reviews survive server restarts (`data/nochach.sqlite3`).
- **NFR-3 Security & Privacy Headers:** Constant-time `lecturer_key` check, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, `Permissions-Policy: microphone=(self), camera=()`, magic-byte upload checks, path sanitization.
- **NFR-4 Graceful Degradation:** Missing LLM/STT API keys fall back cleanly to `NullLLM` / `NullTranscriber` with `partial` statuses; local audio/DB features remain operational.
