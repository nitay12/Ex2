# Assignment Conclusion, Results & 10-Minute Demo Plan

## 1. Results Summary
We designed, documented, and implemented **נוכח (Nochach)** — an end-to-end, KISS, zero-install web platform covering the **Ex2: Vibe Coding & Deep Designing** requirements:

- **Zero-Install Check-In & Spreadsheets (Main Feature):** Dual-band near-ultrasonic acoustic check-in with automatic >40% band adaptation, campus Wi-Fi IP (`NOCHACH_CAMPUS_NETWORKS`) verification reducing `late_code` false flags, 5 s rotating QR fallback on an isolated `/projector` view, live online attendance sheet, and offline CSV (UTF-8 BOM) / multi-sheet RTL XLSX exports.
- **Real-Time & Offline Feedback:** Live reactions (`confused`, `slower`, `example`), topic confusion >30% alerts, anonymous Q&A with instant LLM clarifications, plus offline comment writing via **Service Worker (`/sw.js`) + IndexedDB (`nochach_offline`)** synced automatically across lessons via either session token or checked-in `student_id`.
- **On-the-Spot Custom KISS Polls:** Custom option labels (`A–D`) pushed live to student phones, repeatable across rounds, and revealable to the projector.
- **Background Video ML Summarizer:** [`FFmpegMediaProcessor`](../app/media.py) extracts and compresses video into lightweight mono MP3s and applies Whisper chunking **strictly only above 25 MB** before generating Hebrew summaries and clickable timeline peaks.
- **OCR + LLM Homework Review & Peer Comparison:** Accepts digital PDFs, scanned PDFs (`PyMuPDF`), and images (`Pillow` + `pytesseract`), producing anonymised reviews with numeric scores (`0–100`), class rankings, and explicit peer comparison paragraphs and tables.

### Quantitative Verification Results
- **Automated Test Suite (`pytest -v`):** **81 passed** across 7 test suites (`test_attendance`, `test_qr_projector`, `test_participation`, `test_report`, `test_homework`, `test_export`, `test_lessons`) using isolated SQLite databases, `FakeClock`, `FakeLLM`, `FakeTranscriber`, and temporary PNG/PDF/MP4 test fixtures.
- **Contract & Smoke Check (`verify_app.py`):** **48/48** OpenAPI routes, HTML-JS DOM cross-checks, static asset mounts (`/sw.js`, `/static/offline.js`), and live `uvicorn` `/api/health` startup all passed.

---

## 2. Known Limitations & Deployment Readiness
1. **Local Windows Host vs Docker Container:** `PyMuPDF`, `Pillow`, `pytesseract`, and `ffmpeg-python` are installed in `.venv`, while the OS executables `ffmpeg.exe` and `tesseract.exe` are not installed on local Windows `PATH`. Running via [`Dockerfile`](../Dockerfile) provisions both `ffmpeg` and `tesseract-ocr-heb` automatically.
2. **Classroom Photo Counting:** Per explicit architectural choice, browser camera permissions remain blocked (`Permissions-Policy: camera=()`); attendance evaluation uses real-time expected-vs-checked-in counts, method split, campus Wi-Fi confirmation, and fraud flags rather than CV headcount from a hall photo.
3. **External APIs & HTTPS:** Live smartphone microphone capture (`getUserMedia`), Service Worker background sync, and live ML transcription/review require HTTPS hosting plus `NOCHACH_STT_API_KEY` and `NOCHACH_LLM_API_KEY`.

---

## 3. 10-Minute Live Demo Script
1. **Min 0–2:** Start `uvicorn app.server:app`; open private lecturer link `/lecturer?key=<KEY>` + `/projector?key=<KEY>`. Create lesson (`expected_count`, topics).
2. **Min 2–4:** Open `/` on student phone (`localhost`/HTTPS), save Israeli ID + name, tap **"אני כאן"** -> show real-time check-in + Wi-Fi confirmation; export **XLSX** workbook.
3. **Min 4–6:** Open custom KISS poll (`A: כן`, `B: לא`), vote from phone, toggle **"חשוף תוצאות"** on `/projector`. Toggle offline mode in DevTools, submit a past-lesson comment to **IndexedDB**, return online and watch auto-sync.
4. **Min 6–8:** On `/lecturer/report`, demonstrate video upload (`ffmpeg` audio extraction & conditional `> 25 MB` chunking pipeline) and clickable reaction peaks.
5. **Min 8–10:** On `/lecturer/homework`, submit assignment PDF/image -> show OCR text extraction, scores, rankings, and explicit peer comparison table/paragraph.
