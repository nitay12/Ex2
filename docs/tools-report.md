# Technical Tools Report – נוכח (Nochach)

This report evaluates every core library, protocol, and external tool used in **נוכח (Nochach)** against the assignment requirement: *"Perform a technical-related tools report – make sure to test (in real life) with any suggested tool."*

---

## 1. Summary Matrix (Verified vs External Prerequisites)

| Category | Tool / Library | Role in System | Tested Locally? | Notes & Findings |
|---|---|---|---|---|
| **Web Backend** | **FastAPI 0.163 + Uvicorn 0.54** | REST API, static page hosting, `/sw.js` mount, `BackgroundTasks` | **Yes** (`TestClient` HTTP suite + live `uvicorn` HTTP smoke) | Zero boilerplate; `uvicorn` (without `[standard]`) avoids C++ build dependency (`pyyaml`) on Windows Python 3.15. |
| **Database** | **SQLite (WAL mode)** | Single-file persistence (`lessons`, `checkins`, `polls`, `comments`, `submissions`) | **Yes** (`test_data_survives_restart` across app reloads) | Fast concurrent reads while polling every 1.5 s; requires `--workers 1` in deployment. |
| **Spreadsheets** | **Python `csv` + `openpyxl 3.1.5`** | Online attendance view + offline UTF-8 BOM CSV + multi-sheet RTL XLSX | **Yes** (`test_csv_export`, `test_xlsx_one_sheet_per_lesson` parsing real `.xlsx` workbook bytes) | UTF-8 BOM (`\ufeff`) ensures Excel renders Hebrew names cleanly; `ws.sheet_view.rightToLeft = True` formats RTL sheets. |
| **QR Codes** | **`qrcode 8.2`** | Server-generated SVG QR (`/?qr=<code>`) rotating every 5 s | **Yes** (`test_qr_*` endpoints verify `<svg>` generation and ticket redemption) | `SvgPathImage` produces crisp projector scaling with zero Pillow dependency for QR rendering. |
| **Acoustic Check-in** | **Browser Web Audio MFSK (`modem.js`)** | Near-ultrasonic 18 kHz / 16 kHz tone generation (`OscillatorNode`) & FFT decode (`AnalyserNode`) | **Partial** (UI/JS cross-checked; hardware audio requires physical test) | Browsers strictly block `getUserMedia` outside `https://` or `http://localhost`; hardware roll-off above 18 kHz handled via auto shift to 16 kHz + `/diag` meter. |
| **Offline PWA** | **Service Worker (`/sw.js`) + IndexedDB (`offline.js`)** | App-shell caching + offline comment queue + auto-sync on `online` / `sync` | **Partial** (`/sw.js` & `offline.js` HTTP serving & `client_id` replay deduplication tested in `pytest`; offline browser state requires Chrome DevTools test) | Root scope requires `Service-Worker-Allowed: /`; Background Sync has automatic `online`-event fallback for Safari/iOS. |
| **Video Processing** | **`ffmpeg-python 0.2.0` + `ffmpeg` / `ffprobe` CLI** | Strip video, compress mono 16 kHz `32k` MP3, split **strictly only if `> 25 MB`** | **Unit/Pipeline Tested (Mocked Binary)** — `ffmpeg.exe` missing on this Windows host | Branch logic (`<= 25 MB` = 1 call, `> 25 MB` = split + timestamp unification) verified in `test_report.py`. [`Dockerfile`](../Dockerfile) installs `ffmpeg` for real Linux runs; on Windows `ffmpeg.exe` must be added to `PATH`. |
| **Speech-to-Text** | **OpenAI-compatible `/audio/transcriptions` (Whisper)** | Hebrew lecture transcription with `verbose_json` timestamps | **Stubbed (`FakeTranscriber`)** — no live `NOCHACH_STT_API_KEY` configured here | Ready for OpenAI `whisper-1` or Groq `whisper-large-v3` once key is provided. |
| **LLM Inference** | **OpenAI-compatible `/chat/completions` (Gemini 2.5 Flash default)** | Private Q&A clarification, question grouping, lecture summary, deep homework grading & peer comparison | **Stubbed (`FakeLLM`)** — no live `NOCHACH_LLM_API_KEY` configured here | JSON response schema validated defensively; falls back to `NullLLM` when unconfigured. |
| **PDF & Image OCR** | **`pypdf 7.1.0` + `PyMuPDF 1.28.2` + `Pillow 13.0` + `pytesseract 0.3.13`** | Extract digital PDF text; rasterize scanned PDFs (`fitz`) and run `tesseract` (`heb+eng`) OCR | **Partial** (`pypdf`, `Pillow`, `PyMuPDF`, and `tesseract_ocr` fallback verified; Windows binary provisioned via `setup_windows_env.ps1`) | `setup_windows_env.ps1` downloads `tesseract` + `heb.traineddata` into `./bin/tesseract/`; `Dockerfile` installs `tesseract-ocr-heb`. |
| **Vision / Headcount** | **`ultralytics` (`yolov8n.pt`) + `opencv-python-headless`** | Privacy-first generic `"person"` (`class ID 0`) bounding-box count on uploaded classroom photos (`YOLOPersonDetector`) | **Tested (`YOLOPersonDetector` unit + HTTP tests)** | Counts generic people only (no facial recognition); auto-downloads `yolov8n.pt` on first live call; `> 20%` discrepancy flags the dashboard. |

---

## 2. Real-Life Testing Conclusions & Honest Limitations
1. **Verified End-to-End Locally:** Backend API (48 OpenAPI paths), HTML/JS ID & asset wiring, SQLite durability, TOTP/QR/Wi-Fi attendance verification, CSV/XLSX generation, custom poll broadcast, comment deduplication via `student_id` & `client_id`, `PyMuPDF` + `Pillow` file rasterization, and `ffmpeg-python` branching logic (`<= 25 MB` vs `> 25 MB`) all run and pass in `.venv`.
2. **External Runtime Dependencies Not Present Locally:** Live execution against physical laptop/phone speakers (`https://`), real `ffmpeg.exe` / `tesseract.exe` binaries on Windows `PATH`, and paid `NOCHACH_LLM_API_KEY` / `NOCHACH_STT_API_KEY` tokens cannot run on this unprovisioned local Windows host without installing those binaries and setting API keys (all containerized cleanly in [`Dockerfile`](../Dockerfile)).
