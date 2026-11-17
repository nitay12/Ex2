אפליקציית נוכחות חכמה, משוב בזמן אמת ואופליין, סקרים, סיכומי וידאו וסקירת מטלות מבוססת-AI להרצאות — ללא התקנה וללא חשבונות.

# נוכח (Nochach – "Present")

## Problem Statement & Scope
Large university lectures suffer from slow, cheat-prone attendance sheets, silent classrooms where confused students hesitate to speak up, fragmented post-class feedback, and delayed homework feedback that misses broader class context.

**נוכח ("Present")** solves this end-to-end with a **KISS** web application (no app install, no student accounts, no Moodle/Zoom/portal integration, ready for a 10-minute live demo):

- **Auto Attendance, YOLO Photo Cross-Check & Spreadsheets:** The lecturer laptop broadcasts a 30 s rotating 6-digit TOTP code as near-ultrasonic MFSK tones (`18 kHz`, auto-shifting to `16 kHz` on `>40%` errors/flags). Student phones tap **"אני כאן"** (`AnalyserNode`, zero recording) or scan a 5 s rotating **QR fallback** (`/projector`). Lecturers can also upload a classroom photo for privacy-first **YOLOv8 Nano (`yolov8n.pt`) generic person counting** (no facial recognition), flagging discrepancies `> 20%` vs digital check-ins, monitor flags/Wi-Fi, and export **online tables**, **CSV (UTF-8 BOM)**, and multi-sheet **RTL XLSX** workbooks.
- **Real-Time & Offline Comments (`Service Worker` + `IndexedDB`):** Checked-in students send live polls, reactions, topic confusion signals, and anonymous questions (with instant private LLM clarifications). Comments remain open permanently across subsequent classes, accept a verified checked-in `student_id` or session token without storing PII, and **auto-queue in IndexedDB via `/sw.js`** when offline to auto-sync on reconnect.
- **KISS Custom Polls:** Lecturers type optional custom text labels for options `A–D` (or open with one click for verbal options) and broadcast them directly to student phones and `/projector`.
- **ML Class Video Summary (`FFmpeg` + Whisper):** Uploading recorded video (`mp4`/`webm`) or audio triggers background **`ffmpeg-python`** extraction & compression to lightweight MP3, splitting into chunks **strictly ONLY if `> 25 MB`**, then unifying transcripts, LLM Hebrew summary, reaction timeline peaks, and draft Q&A.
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
| `/` | Student | One-time ID/name setup, sound & QR check-in, custom KISS polls, reactions, topic confusion, Q&A, offline SW+IndexedDB comments, past lessons, PDF/image homework & peer comparison |
| `/sw.js` | Browser | Service Worker caching shell + past lessons and replaying IndexedDB offline comment queue |
| `/diag` | Student | Hidden diagnostics page with dual-band signal meter (`high` / `low`), SNR, sample rate, decoded frames |
| `/lecturer?key=<KEY>` | Lecturer | Lesson controls, live broadcast, Next Topic, attendance monitor & CSV/XLSX export, QR/band toggles, custom-option polls, grouped questions, comments |
| `/lecturer/report?key=<KEY>&lesson=<ID>` | Lecturer | Video/audio + PDF slides upload, FFmpeg + Whisper summary, media player synced to reaction peaks, draft Q&A & topic summaries |
| `/lecturer/homework?key=<KEY>` | Lecturer | Create exercises, OCR upload inspection, run anonymised LLM review + explicit peer comparison & rankings, edit/hide, release |
| `/projector?key=<KEY>` | Projector | Public screen showing only rotating QR fallback or revealed custom-option polls |

---

## Running Automated Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v   # Windows
pytest -v                                  # Linux/macOS
```

84 automated tests run via HTTP API + unit seams with fresh SQLite databases, `FakeClock`, and injectable adapters (`FakeLLM`, `FakeTranscriber`, `PassthroughMediaProcessor`, `FakeDetector`, mock OCR).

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
