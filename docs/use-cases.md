# Use Cases – נוכח (Nochach)

## Actor Summary
- **Student:** Uses smartphone browser at `/` (and `/diag` for acoustic signal testing).
- **Lecturer:** Uses laptop/desktop browser at `/lecturer`, `/lecturer/report`, `/lecturer/homework`, and second screen `/projector`.

---

## Student Use Cases

### UC-S1: Check in to Live Lecture (Sound / QR Fallback)
- **Actor:** Student
- **Preconditions:** Active lesson with open attendance window (or visible QR code). Valid HTTPS / `localhost` context for microphone.
- **Main Flow:**
  1. Student enters 9-digit Israeli ID (validated locally & server-side) and full name once (`localStorage`).
  2. Student taps **"אני כאן"**. Browser activates `AnalyserNode` (no audio recording) and listens for the 6-digit ultrasonic TOTP frame.
  3. On decode, client sends `POST /api/checkin`; server validates TOTP window, checks campus IP & device ID flags, stores check-in, and returns anonymous `lesson_token`.
- **Alternative Flow (QR Fallback):** If mic is blocked or times out (~25 s), student scans rotating 5 s projector QR with native phone camera (`/?qr=...`), redeems a 3-minute ticket via `/api/qr/redeem`, and completes check-in.

### UC-S2: Participate in On-the-Spot Custom KISS Poll
- **Actor:** Student (checked-in with token)
- **Preconditions:** Lecturer opened a poll (with or without custom A–D answer texts).
- **Main Flow:**
  1. Student sees question + custom text labels on `A`, `B`, `C`, `D` buttons via `GET /api/student/live`.
  2. Student selects an option and optional confidence level (`guess`, `fairly`, `sure`); submits `POST /api/polls/{poll_id}/answer`.
  3. After lecturer reveals results, distribution bars with option labels appear on the phone.

### UC-S3: Write Live & Offline Comments / Suggestions (`Service Worker + IndexedDB`)
- **Actor:** Student (online during lesson or offline/asynchronous after lesson)
- **Preconditions:** Student profile saved with checked-in `student_id` or stored `lesson_token`.
- **Main Flow (Offline):**
  1. Network connection drops (`navigator.onLine === false`). App shell and past lessons load from Service Worker cache (`/sw.js`).
  2. Student writes feedback on either the Live tab or Past Lessons tab (even if a newer lesson has already started).
  3. Client saves `{ client_id, lesson_id, text, student_id, token }` in IndexedDB (`nochach_offline`) and shows pending sync status.
  4. Once connectivity returns, `NochachOffline.flushCommentQueue()` / SW `sync` posts the queued comment to `/api/lessons/{id}/comments`.
  5. Server verifies either lesson token or `student_id` in `checkins` for that lesson and stores the comment anonymously with `client_id` deduplication.

### UC-S4: Submit Assignment (PDF / Scanned PDF / Image) & View Peer Comparison Review
- **Actor:** Student
- **Preconditions:** Open exercise before `deadline`.
- **Main Flow:**
  1. Student selects a PDF (digital or scanned) or image (`.png`/`.jpg`/`.webp`) and submits via `POST /api/exercises/{id}/submission`.
  2. Server extracts text (`pypdf` -> fallback `PyMuPDF` + `pytesseract` OCR) and returns a `receipt`.
  3. After lecturer releases results, student queries `GET /api/exercises/{id}/mine?receipt=...` and sees numeric score (`0–100`), class rank, class average/highest score, explicit comparison paragraph & table vs class average and best solutions, and per-criterion feedback.

---

## Lecturer Use Cases

### UC-L1: Conduct Lesson, Manage Attendance & Export Spreadsheets
- **Actor:** Lecturer
- **Main Flow:**
  1. Open private link `/lecturer?key=<KEY>`, fill title, expected student count (or attach an optional **CSV / XLSX student roster**), duration, and topics, then click **"התחל שיעור"**.
  2. Laptop plays MFSK audio; `/projector` displays safe public QR/poll screen.
  3. Lecturer tracks live count vs expected missing count, flags (`late_code`, `shared_device`), views missing students from any imported roster (or uploads/clears a CSV/XLSX list mid-lesson), optionally uploads a classroom photo for privacy-first **YOLOv8 person-box counting** (`> 20%` discrepancy warning), and exports online live table or offline **CSV** / multi-sheet RTL **XLSX** (including `absent` rows when a roster is loaded).

### UC-L2: Launch On-the-Spot KISS Poll with Custom Answer Texts
- **Actor:** Lecturer
- **Main Flow:**
  1. Enter optional question text and optional labels for options `A`..`D` (e.g., `A: כן`, `B: לא`).
  2. Click **"פתח סקר חדש"** -> custom labels immediately reach student phones.
  3. Monitor live response breakdown by confidence, optionally click **"שאל שוב"** (carries custom options to round 2), then **"חשוף תוצאות"**.

### UC-L3: Upload Zoom/Meet Video & Generate ML Summary + Reaction Timeline
- **Actor:** Lecturer
- **Preconditions:** Lesson ended (`ended_at IS NOT NULL`).
- **Main Flow:**
  1. Upload video (`mp4`/`webm`) or audio plus recording start time (and optional PDF slides) on `/lecturer/report`.
  2. Background task runs `FFmpegMediaProcessor` to strip video and compress into a lightweight MP3 (`32k`, mono, 16 kHz).
  3. If compressed MP3 `<= 25 MB`, Whisper transcribes it in one shot; **only if `> 25 MB`**, processor splits it into chunks, transcribes each, and unifies text + timestamps.
  4. LLM generates Hebrew lecture summary, suggested topic splits, draft answers, and focused topic summaries; lecturer reviews clickable recording timeline peaks and publishes answers/summaries.

### UC-L4: Run OCR + LLM Homework Review & Release Peer Comparisons
- **Actor:** Lecturer
- **Preconditions:** Exercise deadline passed (`now >= deadline`).
- **Main Flow:**
  1. On `/lecturer/homework`, inspect submissions (including OCR-extracted text from images/scanned PDFs).
  2. Click **"התחל בדיקת AI"** -> server anonymises submissions and sends each with lecturer solution + up to 5 peers to LLM, computes `score`, `rank`, `peer_stats`, and `comparison_table` / `peer_comparison_paragraph`.
  3. Edit any score/paragraph/criterion feedback or hide a submission, then click **"שחרר משוב וציונים לסטודנטים"**.
