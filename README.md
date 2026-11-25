אפליקציית נוכחות חכמה, משוב בזמן אמת ואופליין, סקרים, סיכומי וידאו וסקירת מטלות מבוססת-AI להרצאות — ללא התקנה וללא חשבונות.

# נוכח (Nochach – "Present")

## Problem Statement & Scope
Large university lectures suffer from slow, cheat-prone attendance sheets, silent classrooms where confused students hesitate to speak up, fragmented post-class feedback, and delayed homework feedback that misses broader class context.

**נוכח ("Present")** solves this end-to-end with a **KISS** web application (no app install, no student accounts, no Moodle/Zoom/portal integration, ready for a 10-minute live demo):

- **Auto Attendance, Class Roster Import, YOLO Photo Cross-Check & Spreadsheets:** The lecturer laptop broadcasts a 30 s rotating 6-digit TOTP code as near-ultrasonic MFSK tones (`18 kHz`, auto-shifting to `16 kHz` on `>40%` errors/flags). Student phones tap **"אני כאן"** (`AnalyserNode`, zero recording) or scan a 5 s rotating **QR fallback** (`/projector`). Lecturers can optionally **upload a CSV or Excel (`.xlsx`) class roster** at lesson start or mid-lesson to auto-set `expected_count`, see present vs missing students live, and include `absent` rows in exports; verify campus Wi-Fi IP ranges (`NOCHACH_CAMPUS_NETWORKS`); upload a classroom photo for privacy-first **YOLOv8 Nano (`yolov8n.pt`) generic person counting** (no facial recognition), flagging discrepancies `> 20%` vs digital check-ins; and export **online tables**, **CSV (UTF-8 BOM)**, and multi-sheet **RTL XLSX** workbooks.
- **Real-Time & Offline Comments (`Service Worker` + `IndexedDB`):** Checked-in students send live polls, reactions, topic confusion signals, and anonymous questions (with instant private LLM clarifications). Comments remain open permanently across subsequent classes, accept a verified checked-in `student_id` or session token without storing PII, and **auto-queue in IndexedDB via `/sw.js`** when offline to auto-sync on reconnect.
- **KISS Custom Polls:** Lecturers type optional custom text labels for options `A–D` (or open with one click for verbal options) and broadcast them directly to student phones and `/projector`.
- **ML Class Video & Presentation (Slides) Summary (`FFmpeg` + Whisper + LLM):** Uploading lecture slides (`.pdf` including scanned PDFs via OCR, or PowerPoint `.pptx`) lets lecturers generate an instant **AI presentation summary** (`POST /api/lecturer/lessons/{id}/slides/summarize`) and optionally publish it to students — even without a video recording. Uploading recorded video (`mp4`/`webm`) or audio triggers background **`ffmpeg-python`** extraction & compression to lightweight MP3, splitting into chunks **strictly ONLY if `> 25 MB`**, then unifying transcripts, LLM Hebrew summary, reaction timeline peaks, and draft Q&A.
- **OCR + LLM Homework Review & Peer Comparison:** Accepts digital PDFs, scanned PDFs (`PyMuPDF` + `pytesseract`), and images (`Pillow` + `pytesseract`). Anonymised submissions are reviewed by the LLM against the lecturer's solution and class peers, generating numeric **scores (`0–100`)**, **class rankings**, and an explicit **peer comparison paragraph & table** vs class average and best solutions.

---

## Documentation Deliverables (Ex2)

| Deliverable | Document |
|---|---|
| Statement of Work (SoW) | [`docs/sow.md`](docs/sow.md) |
| Software Requirements Specification (SRS) | [`docs/srs.md`](docs/srs.md) |
| Technical Tools Report (Real-Life Verification) | [`docs/tools-report.md`](docs/tools-report.md) |
| Student & Lecturer Use Cases | [`docs/use-cases.md`](docs/use-cases.md) |
| Architecture & Mermaid UML Diagrams (Class + Sequence) | [`docs/architecture.md`](docs/architecture.md) |
| Testing Strategy | [`docs/testing-strategy.md`](docs/testing-strategy.md) |
| Conclusion, Results & 10-Minute Demo Guide | [`docs/conclusion.md`](docs/conclusion.md) |
| Detailed System Design & Data Model | [`docs/design.md`](docs/design.md) |
| Domain Glossary & ADRs | [`GLOSSARY.md`](GLOSSARY.md), [`docs/adr/`](docs/adr/) |

---

## Quick Start (Local)

### Prerequisites
- Python 3.11+ (`.venv` preconfigured on Windows)
- System binaries for optional live media/OCR processing:
  - **`ffmpeg` & `ffprobe`** on `PATH` (for video-to-MP3 compression & `> 25 MB` splitting)
  - **`tesseract` (`tesseract-ocr` + `heb` traineddata)** on `PATH` (for scanned PDF & image homework OCR)
  *(Both are installed automatically in the [`Dockerfile`](Dockerfile) container image.)*

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Download standalone ffmpeg + tesseract-ocr (with Hebrew heb.traineddata) into ./bin/ and wire PATH:
powershell -ExecutionPolicy Bypass -File .\setup_windows_env.ps1
.\.venv\Scripts\python.exe -m uvicorn app.server:app --reload
```

### Linux / macOS
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.server:app --reload
```

On startup, the server prints the private lecturer link (`data/lecturer_key.txt` if `NOCHACH_LECTURER_KEY` is unset):
```text
WARNING:  Lecturer link (keep private): http://localhost:8000/lecturer?key=<KEY>
```

> **HTTPS Note:** Browsers allow microphone capture (`getUserMedia`) and Service Workers only on `https://` or `http://localhost`.

---

## Pages

| Path | Audience | Purpose |
|---|---|---|
| `/` | Student | Topic-organized smartphone app: one-time ID/name setup, sound & QR check-in, custom KISS polls, pace/topic confusion, anonymous Q&A, offline SW+IndexedDB comments, published slides & lesson summaries, PDF/image homework & peer comparison |
| `/sw.js` | Browser | Service Worker caching student app shell + past lessons (`nochach-shell-v3`, bypassing `/lecturer*` and `/projector*`) and replaying IndexedDB offline comment queue |
| `/diag` | Student | Hidden diagnostics page with dual-band signal meter (`high` / `low`), SNR, sample rate, decoded frames |
| `/lecturer?key=<KEY>` | Lecturer | Topic-organized dashboard (`נוכחות`, `הבנת הכיתה`, `סקרים`, `שאלות והערות`, `הצג הכל`), one-click full-classroom demo seeder, CSV/XLSX roster import & missing-student tracking, YOLO photo headcount with numbered green bounding-box overlay, live broadcast, attendance monitor & CSV/XLSX export |
| `/lecturer/report?key=<KEY>&lesson=<ID>` | Lecturer | In-browser AI API key setup (`data/ai_config.json`), PDF/PPTX slides AI summary & student publishing (auto-creating a lesson if none exists), video/audio upload (`FFmpeg` + Whisper), media player synced to reaction peaks, draft Q&A & topic summaries |
| `/lecturer/homework?key=<KEY>` | Lecturer | Create exercises, OCR upload inspection, run anonymised LLM review + explicit peer comparison & rankings, edit/hide, release |
| `/projector?key=<KEY>` | Projector | Public screen showing only rotating QR fallback or revealed custom-option polls |

---

## Running Automated Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v   # Windows
pytest -v                                  # Linux/macOS
```

90 automated tests run via HTTP API + unit seams with fresh SQLite databases, `FakeClock`, and injectable adapters (`FakeLLM`, `FakeTranscriber`, `PassthroughMediaProcessor`, `FakeDetector`, mock OCR).

---

## Implemented Enhancements & Recent Changes

The following enhancements have been implemented and verified across the application, tests, and documentation:

1. **CSV / Excel (`.xlsx`) Class Roster Import & Absent Tracking (`app/files.py`, `app/live.py`, `app/routes/lessons.py`, `app/routes/export.py`):**
   - Lecturers can upload a class list before starting a lesson (`#f-roster-file`) or at any time via `POST /api/lecturer/lessons/{lesson_id}/roster` (and clear it with `DELETE`).
   - [`parse_roster_upload`](app/files.py) supports `.csv` (UTF-8-BOM / UTF-8 / CP1255 / Latin-1, comma / semicolon / tab delimiters) and `.xlsx` (`openpyxl`), recognizing Hebrew and English columns (`ת״ז` / `Student ID`, `שם מלא` / `Name`, or separate `First Name` + `Last Name`) as well as headerless/ID-less name lists.
   - Automatically updates `lessons.expected_count`, computes live present vs missing students via [`match_lesson_roster`](app/live.py), and appends unmatched students as `absent` rows in exported CSV and XLSX spreadsheets without breaking existing columns (`ADR-0002` amended).
2. **Privacy-First Classroom Photo Headcount (`app/vision.py`):**
   - Added [`YOLOPersonDetector`](app/vision.py) (`ultralytics` YOLOv8 Nano `yolov8n.pt` + OpenCV) counting generic COCO `class 0` (`"person"`) bounding boxes on uploaded classroom images with zero facial recognition and no stored photos.
   - Triggers a visual discrepancy warning on `/lecturer` whenever the photo headcount differs by `> 20%` from digital check-ins.
3. **Windows Local Environment Setup Script (`setup_windows_env.ps1`, `app/config.py`):**
   - Automatically downloads standalone `ffmpeg.exe`, `ffprobe.exe`, `tesseract.exe`, and Hebrew OCR data (`heb.traineddata`) into `./bin/` and adds `./bin/` to `PATH` (auto-registered at Python startup by [`register_local_bin`](app/config.py)).
4. **Campus Wi-Fi IP Range Verification (`app/context.py`, `app/routes/checkin.py`, `app/routes/lessons.py`):**
   - Configurable CIDR network ranges (`NOCHACH_CAMPUS_NETWORKS`) mark campus check-ins and suppress `late_code` false flags while still allowing off-campus check-ins to be flagged rather than rejected.
5. **Real-Time & Offline Comments via Service Worker + IndexedDB (`app/static/sw.js`, `app/static/offline.js`, `app/routes/interact.py`):**
   - Students can write comments while offline; `/sw.js` (`Service-Worker-Allowed: /`) and [`NochachOffline`](app/static/offline.js) (`nochach_offline` IndexedDB store) auto-queue entries and sync them on reconnect (`client_id` idempotency).
   - Past-lesson comment threads remain permanently open even after subsequent lessons start, accepting either a session token or a checked-in `student_id` without storing PII (`ADR-0003` amended).
6. **On-the-Spot Custom-Option KISS Polls (`app/routes/interact.py`, `app/routes/projector.py`):**
   - Lecturers can enter custom labels for options `A–D`, pushed in real time to student phones and `/projector` alongside answer counts.
7. **Background Video Audio Compression & Conditional `> 25 MB` Chunking (`app/media.py`, `app/routes/report.py`):**
   - [`FFmpegMediaProcessor`](app/media.py) extracts & compresses uploaded video/audio into mono `16 kHz / 32k` MP3s via `ffmpeg-python`, runs `ffmpeg.probe` and splits into sequential chunks **strictly only when `> 25 MB`**, then unifies segments with shifted timestamps for Hebrew LLM summarization.
8. **OCR Homework Ingestion & Explicit LLM Peer Comparison (`app/files.py`, `app/routes/homework.py`, `app/adapters/llm.py`):**
   - Extracts text from digital PDFs (`pypdf`), scanned PDFs (`PyMuPDF` + `pytesseract`), and `.png`/`.jpg` images with `heb+eng` OCR fallback.
   - Anonymises peer submissions (`[הוסר]`) and outputs numeric scores (`0–100`), competition class rankings, `peer_comparison_paragraph`, and `comparison_table` alongside criteria feedback (`ADR-0005` amended).
9. **Complete Software Engineering Documentation (`docs/`):**
   - Added and synchronized SoW, SRS, Technical Tools Report, Use Cases, Architecture & Mermaid UML Diagrams, Testing Strategy, Conclusion & Demo Script, System Design, Domain Glossary, and ADRs.

10. **AI Presentation (`.pdf` / `.pptx`) Summary & Live API Key Configuration (`app/routes/report.py`, `app/files.py`, `app/config.py`):**
   - Lecturers can upload digital PDFs, scanned PDFs (via OCR), or PowerPoint `.pptx` slide decks and click **"סכם מצגת ב-AI"** (`POST /api/lecturer/lessons/{id}/slides/summarize`) to generate, edit, and optionally publish a structured Hebrew AI summary to students (`POST /api/lecturer/lessons/{id}/slides/summary`) without requiring a video recording.
   - Uploading or summarizing slides when no lesson exists yet automatically initializes a lesson named after the presentation file, and **"עבד דוח מחדש"** (`POST /api/lecturer/lessons/{id}/report/process`) runs cleanly on both active and ended lessons.
   - API keys can be entered directly from the `/lecturer/report` UI (`POST /api/lecturer/ai-config`, persisted in `data/ai_config.json` and activated immediately without restarting), via a root `.env` file ([`.env.example`](.env.example) included), or via environment variables.
11. **Annotated YOLO Auditorium Overlay, One-Click Demo Seeder & Topic-Organized UI (`app/vision.py`, `app/demo.py`, `app/static/`):**
   - Empirically benchmarked and tuned [`YOLOPersonDetector`](app/vision.py) (`imgsz=1920, conf=0.18`) against the real `2000×1500` assignment classroom photo (`35/35` students detected with `0` false positives vs `12` at default `640px`), returning a numbered green bounding-box visual preview on `/lecturer` without saving student photos to disk.
   - Added one-click full-classroom demo seeding (`POST /api/lecturer/demo-seed` in [`app/demo.py`](app/demo.py)), populating a live 35-student lesson, a completed lesson with published AI slides & recording summaries, and an 8-student graded homework exercise with peer comparisons.
   - Redesigned `/lecturer` and `/` (student app) into clean topic-organized navigation views with live counters and status alerts.
12. **Automatic Static-Asset Cache Busting & Resilient UI Controls (`app/main.py`, `app/static/sw.js`, `app/static/common.js`):**
   - [`create_app`](app/main.py) automatically appends `?v=<mtime>` version query strings to all `/static/*.css` and `/static/*.js` references and serves `Cache-Control: no-cache, must-revalidate` headers, while `/sw.js` (`nochach-shell-v3`) purges stale caches and bypasses `/lecturer*` and `/projector*` routes.
   - Hardened all frontend buttons with non-blocking Web Audio initialization (`safeStartAudio`), Hebrew error translation, and instant visual status banners.

---

## Deployment (Docker / HTTPS)

```bash
docker build -t nochach .
docker run -p 8000:8000 -v nochach_data:/data \
  -e NOCHACH_PUBLIC_URL=https://nochach.example.com \
  -e NOCHACH_LLM_API_KEY=... \
  -e NOCHACH_STT_API_KEY=... \
  nochach
```

Run a **single process/worker** (`--workers 1`) because SQLite runs in WAL mode on local disk.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `NOCHACH_DATA_DIR` | `data` (`/data` in Docker) | Directory for `nochach.sqlite3`, `uploads/`, and `lecturer_key.txt` |
| `NOCHACH_LECTURER_KEY` | Auto-generated in `lecturer_key.txt` | Secret protecting `/api/lecturer/*` and `/api/projector/*` |
| `NOCHACH_PUBLIC_URL` | Request base URL | Public HTTPS URL embedded in QR codes and startup link |
| `NOCHACH_TZ` | `Asia/Jerusalem` | Timezone for exported timestamps and Excel dates |
| `NOCHACH_CAMPUS_NETWORKS` | *(empty — off)* | Comma-separated CIDRs of campus Wi-Fi egress ranges |
| `NOCHACH_TRUST_PROXY` | `0` (`1` in Docker) | Read client IP from `X-Forwarded-For` behind TLS proxy |
| `NOCHACH_LLM_API_KEY` | *(empty — LLM off)* | API key for OpenAI-compatible chat endpoint |
| `NOCHACH_LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` | Base URL for chat completions |
| `NOCHACH_LLM_MODEL` | `gemini-2.5-flash` | LLM model name |
| `NOCHACH_STT_API_KEY` | *(empty — STT off)* | API key for OpenAI-compatible `/audio/transcriptions` |
| `NOCHACH_STT_BASE_URL` | `https://api.openai.com/v1` | Base URL for STT |
| `NOCHACH_STT_MODEL` | `whisper-1` | Speech-to-text model name |
