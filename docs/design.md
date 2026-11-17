# נוכח (Nochach) – Design

This document matches the code in `app/`. Every number below comes from `app/config.py` or the module named next to it. If the code changes, update this document. Vocabulary follows [GLOSSARY.md](../GLOSSARY.md). Decisions are recorded in [docs/adr/](adr/).

> **Mockups v0.1 contradict this design in places.** Where they disagree, this document and the code are right. Mockups v0.2 should follow this document.

## 1. Architecture

```mermaid
flowchart LR
  subgraph Browser
    S["Student phone: / and /diag"]
    L["Lecturer laptop: /lecturer, /lecturer/report, /lecturer/homework"]
    P["Projector: /projector"]
  end
  L -- "plays MFSK tones (speakers)" --> S
  P -- "QR code (phone camera app)" --> S
  S -- "HTTPS JSON, polling 1-2 s" --> API
  L -- "HTTPS JSON + key, polling 1-2 s" --> API
  P -- "HTTPS JSON + key" --> API
  subgraph Server["FastAPI (app/)"]
    API["routes/*"] --> DB[("SQLite: NOCHACH_DATA_DIR/nochach.sqlite3")]
    API --> FS[("NOCHACH_DATA_DIR/uploads/")]
    API --> LLM["adapters/llm.py (OpenAI-compatible chat)"]
    API --> STT["adapters/transcription.py (OpenAI-compatible STT)"]
  end
```

One process and one SQLite file, with no message broker and no WebSockets (ADR-0004). Long LLM and transcription jobs run as FastAPI `BackgroundTasks`.

### Modules

| Module | Responsibility |
|---|---|
| `config.py` | `Settings` from env vars, plus all domain constants. Creates or loads the lecturer key. |
| `clock.py` | Clock that can be swapped out. `FakeClock` lets tests move time forward. |
| `db.py` | Schema, plus a thread-safe wrapper around one SQLite connection (WAL, `tx()` for atomic blocks). |
| `totp.py` | HOTP/TOTP class code, verification of the current and previous window, and short QR codes. |
| `context.py` | `Ctx`, lecturer-key and lesson-token checks, Israeli ID validation, client IP and campus network check, lesson-state helpers. |
| `live.py` | Read models shared by the dashboard, the student page, the projector and the report (poll results, reaction shares, topic stats). |
| `routes/lessons.py` | Start lesson, next topic, end lesson. Attendance window, QR toggle, band, broadcast feed, lecturer live dashboard. |
| `routes/checkin.py` | Check-in (sound or QR), failure reports, automatic band switch, QR redeem, student live state. |
| `routes/interact.py` | Polls, reactions, topic confusion, questions (clarification, grouping), comments. |
| `routes/report.py` | Recording and slides upload, background report pipeline, timeline and peaks, draft answers, focused summaries, student lesson pages. |
| `routes/homework.py` | Exercises, submissions, anonymisation, review, class patterns, edit/hide, release. |
| `routes/export.py` | Attendance table, CSV export per lesson (UTF-8 BOM), XLSX export with one RTL sheet per lesson. |
| `routes/projector.py` | Projector state and QR SVG. |
| `main.py` / `server.py` | App factory (settings, clock and adapters can be injected) and the production entry point (`uvicorn app.server:app`), which logs the lecturer link. |
| `static/` | Plain HTML/JS pages (Hebrew, RTL), including the acoustic modem. |

## 2. Data model (summary)

| Table | Holds | Identity? |
|---|---|---|
| `lessons` | title, expected count, planned duration, TOTP `secret` (20 random bytes), start/end, `attendance_closes_at`, `band`, `qr_open`, `photo_count`, `photo_at`, slides/recording/transcript, report status, summary | – |
| `topics` | per-lesson ordered topics; `auto`, `suggested`, `alert_at`, focused `summary` + `summary_published` | – |
| `checkins` | student ID (9-digit), name, device ID, time, method, `late`, `flags` (JSON), `signal_db`, band, `wifi`. Unique per (lesson, student) | **yes** |
| `lesson_roster` | optional lecturer-imported class roster (`student_id`, `name`, `added_at`) from CSV/XLSX to auto-update expected count and track missing students (amended ADR-0002) | **yes** (lecturer only) |
| `checkin_events` | sound check-in outcomes per band (`ok`, `flagged`, `invalid`, `failed`) for the band switch | device only |
| `lesson_tokens` | `token`, `lesson_id` – **no identity, no timestamp, `WITHOUT ROWID`** | no |
| `qr_tickets` | ticket, lesson, expiry, used | no |
| `polls`, `poll_answers` | rounds linked by `root_id`, custom `options_json` (A–D labels); answers keyed by (poll, token) | token |
| `reactions` | keyed by (lesson, token, kind, clock minute) | token |
| `topic_confusion` | keyed by (topic, token) | token |
| `questions` | text, topic, answered-in-class, group label, clarification, draft/answer status | **no token stored** |
| `comments` | text, time, optional `client_id` for idempotent offline sync | **no token/ID stored** |
| `exercises` | requirements, criteria, deadline, solution, review status, `peer_stats_json`, released | – |
| `submissions` | student ID, name, receipt, file path, `mime_type`, extracted text (PDF/OCR), review JSON (score, rank, peer comparison), hidden, edited. Unique per (exercise, student) | **yes** (lecturer only) |

Student IDs are Israeli ID numbers. The check digit is validated, and IDs of 5–9 digits are zero-padded to 9. Names must be 2–60 characters after collapsing whitespace.

## 3. Attendance

### 3.1 Class code

- TOTP (RFC 6238), HMAC-SHA1, 6 digits, **30 s** step, with a separate secret for each lesson.
- The server accepts the **current** and the **previous** window. A previous-window code that arrives more than **5 s** after the code changed gets the `late_code` flag. It is still accepted.
- `GET /api/lecturer/broadcast` gives the laptop `code`, `next_code` and `rotates_in`, so the laptop can switch to the new code exactly when it changes. Students never receive the code from the server (`/api/student/live` does not contain it).

### 3.2 Acoustic modem (MFSK, `app/static`)

**Transmitter (lecturer laptop, Web Audio oscillator):**

- 12 symbols. Symbols 0–9 are digits, **10 = MARK**, **11 = REPEAT**.
- Tone for symbol *s*: high band = 18000 + 150·*s* Hz (18000–19650 Hz). Low band = 16000 + 150·*s* Hz (16000–17650 Hz).
- **Frame** = MARK, then the 6 code digits, then 1 checksum digit, where checksum = $\left(\sum_{i=0}^{5} (i+1)\cdot d_i\right) \bmod 10$.
- **REPEAT** replaces a digit that equals the digit before it, so two tones in a row always differ (`5 5 5` → `5 R 5`). This lets the decoder find symbol edges without clock recovery.
- Each symbol lasts **90 ms**, with **8 ms** raised/lowered amplitude ramps to avoid audible clicks. There is a gap of about **200 ms** between frames. One frame takes about 0.9 s, so each 30 s window repeats the code many times.

**Receiver (student phone):**

- Uses `getUserMedia` with a Web Audio `AnalyserNode` (FFT). It does **not** use `MediaRecorder`, so audio is never recorded or uploaded.
- For each analysis frame, it compares the energy at the 12 tone bins with a **noise floor**. A symbol counts only if it is clearly above the floor.
- A symbol must be seen in **≥ 2 consecutive analysis frames** to be accepted.
- It decodes **both bands at the same time**, so a band switch in the middle of listening still works.
- It stops at the **first valid frame** (MARK, 7 digits, checksum OK) and sends `POST /api/checkin` with `method=sound`, the code and the measured `signal_db`.
- It **gives up after 25 s**, shows "couldn't hear", and reports `POST /api/checkin/failure` (reason `timeout`). The QR fallback is then offered.
- It keeps the screen on with the **Screen Wake Lock API** while listening.
- The checksum only filters noise on the client. The real check is TOTP verification on the server.

### 3.3 Automatic band switch (`checkin.maybe_switch_band`)

Only events recorded while the lesson is in the **high** band count:

- *errors* = number of **distinct devices** that reported `failed` or `invalid`, plus the number of **flagged** sound check-ins.
- *total* = *errors* + **clean `ok`** sound check-ins.
- **Switch to low** when *total* ≥ **5** and *errors* / *total* > **40%**.

The rule is checked after every invalid code, failure report and sound check-in. Automatic switching only goes high → low. The lecturer can switch either way by hand (`POST /api/lecturer/lessons/{id}/band`). The current band is sent to the laptop through `broadcast` and to phones through `student/live`.

### 3.4 Check-in rules (`POST /api/checkin`)

1. Validate the ID, name and device ID. If no lesson is live, return `no_lesson`.
2. **Sound:** the attendance window must be open (otherwise `closed`). Verify the TOTP code (otherwise `invalid_code`, recorded as an `invalid` event). If the code is late beyond the grace period and the request is not from the campus network, add `late_code`.
   **QR:** the QR ticket must exist, belong to this lesson, be unused and not expired (otherwise `qr_expired`). QR check-in **does not** require the attendance window to be open. That is how the final QR works after the window has closed.
3. If the student is already checked in, return `already` with the original time.
4. `late` = more than **10 min** after the lesson started.
5. If the same device ID already checked in another student in this lesson, add `shared_device` to the new check-in **and** to the earlier ones.
6. In a single transaction: insert the check-in, insert a fresh **lesson token**, and mark the QR ticket as used. Return `ok` with the token.

Flags never reject a check-in. They appear in the lecturer's flag list and in the export.

### 3.5 Attendance window

The window closes on its own **15 min** after the lesson starts (`attendance_closes_at`). The lecturer can reopen it for N minutes (default 5, 1–120) or close it now. Ending the lesson closes it. The broadcast is active only while the window is open.

### 3.6 QR fallback (`routes/projector.py`, `checkin.redeem_qr`)

- The projected URL is `{NOCHACH_PUBLIC_URL or request base}/?qr={code}`. The code is the first 10 hex characters of HMAC-SHA256(lesson secret, `"qr:{counter}"`). It uses a different key space from the TOTP code.
- The code changes every **5 s**. Redeem accepts the **current + 2 previous** windows (3 windows, so about 10–15 s), which leaves time to scan.
- `POST /api/qr/redeem` exchanges the code for a **single-use QR ticket valid for 3 min**, so a first-time student has time to type their ID and name.
- The QR is visible when the lecturer turns it on, or automatically during the **last 5 min of the planned duration** (the final QR). The projector marks the final QR as `final`.
- `Permissions-Policy: camera=()` means the web app never uses the camera. Students scan with the phone's own camera app, which opens the URL.

### 3.7 Campus Wi-Fi verification

Browsers cannot read the Wi-Fi BSSID or SSID. Instead, the server checks whether the request's **source IP** is inside the campus egress ranges listed in `NOCHACH_CAMPUS_NETWORKS` (comma-separated CIDRs). Behind a TLS proxy, set `NOCHACH_TRUST_PROXY=1` so the first `X-Forwarded-For` address is used.

- When verification succeeds, the **`late_code` flag is not added** (being on campus shows the student is not relaying from far away).
- **`shared_device` is never suppressed.**
- The result is stored per check-in (`wifi`), and the dashboard shows a count.
- Limits: this checks the network, not the room. Students on campus but outside the room pass. The first `X-Forwarded-For` entry can be forged by a client if the proxy appends to it instead of replacing it. The only effect is that a `late_code` flag is not added, because verification never accepts a check-in by itself.

### 3.8 Classroom photo cross-validation (YOLO)

On `/lecturer`, the lecturer can upload a classroom photo (`POST /api/lecturer/lessons/{id}/attendance/photo-count`) to cross-check physical headcount without facial recognition or browser webcam streaming (`Permissions-Policy: camera=()` remains disabled). `YOLOPersonDetector` (`app/vision.py`) runs `ultralytics` (`yolov8n.pt`, auto-downloaded on first use) filtering exclusively on COCO class `0` (`"person"`), discards the photo from memory without storing faces, saves `photo_count` and `photo_at` on `lessons`, and flags any discrepancy `> 20%` (`|checked_in - people_count| / max(checked_in, people_count) > 0.20`) on the dashboard.

### 3.9 Optional CSV / XLSX class roster import (amended ADR-0002)

In addition to manual `expected_count`, the lecturer can upload a `.csv` or `.xlsx` student list (`POST /api/lecturer/lessons/{id}/roster`) before starting or mid-lesson. `parse_roster_upload()` (`app/files.py`) supports Hebrew/English column headers (`ת״ז`/`Student ID`, `שם מלא`/`Name`, or `First Name` + `Last Name`) as well as headerless lists and ID-less name lists. Importing replaces `lesson_roster`, sets `expected_count`, lists unmatched missing students on `/lecturer`, and appends `absent` rows when exporting CSV/XLSX (`export.py`).

## 4. Anonymity model (ADR-0003)

- A check-in returns a random **lesson token** (`secrets.token_urlsafe(18)`). The phone sends it as `X-Lesson-Token` for all participation.
- `lesson_tokens(token, lesson_id)` has **no student ID, no device ID and no timestamp**. It is `WITHOUT ROWID`, so rows are physically ordered by the random token, not by insertion order. Matching rows to the check-in order is not possible from the database.
- Poll answers, reactions and topic confusion store the token only to keep "one per student" rules. Questions and comments do not store the token at all.
- Students never see other students' confusion numbers. They see poll results only after **reveal**.
- **Known limit:** the database cannot link participation to identity, but whoever runs the server could still use **web server or proxy logs, IP addresses and request timing** (the check-in request and the first participation request come from the same IP) to link them. Small classes also make it easier to guess. The app does not write its own access logs, but the hosting platform may. Anonymity is "not linkable from stored data", not "unlinkable against the server operator".

## 5. Live participation rules

| Feature | Rule |
|---|---|
| Quick poll | Choices A–D with optional custom text labels per option (`options_json`), optional confidence (`guess`, `fairly`, `sure`). An answer can be changed while the poll is open. Opening a poll (or asking again) closes any open poll. **Ask again** creates round *n+1* with the same `root_id`, question, and custom options. Results go to students and the projector only after **reveal**. |
| Reactions | `confused`, `slower`, `example`. At most one per token per kind per clock minute (extra taps return `counted: false`). The dashboard shows the share of checked-in students in the last **60 s**. `confused` is highlighted when it is > **15%**. |
| Topic confusion | Once per token per topic, and it can be removed. Only started topics of the live lesson can be marked. **Topic alert** when the share of checked-in students is > **30%**, and `alert_at` stores the first time. |
| Questions | Live lesson only. The LLM may return a private **clarification** shown only to the asker (15 s timeout; none if it fails). The student is told the question waits for the end of the current topic. The lecturer view groups open questions with the LLM at most every **60 s**, only when ≥ 2 open questions exist and some are ungrouped. If grouping fails, the plain list is shown. The lecturer marks questions answered in class. |
| Comments | Always remain open across subsequent lessons (`comments_open` returns `True`). Accepted via either `X-Lesson-Token` OR verified checked-in `student_id` for that lesson (stored with optional `client_id`, still with no `student_id` or `token` in `comments`). Offline notes are queued in IndexedDB (`nochach_offline`) and auto-synced by client + Service Worker (`/sw.js`). |

## 6. Lesson report pipeline (`report.process_report`)

The lecturer ends the lesson, then uploads the recording (audio/video, ≤ 200 MB, with the wall-clock time the recording started) and optionally the slides (PDF, ≤ 20 MB; text extracted with `pypdf`). Processing runs in the background. **Each step is independent.** A failure is recorded and the remaining steps still run:

1. **Extract, compress, and transcribe (`media.py`):** In the background, `FFmpegMediaProcessor` (`ffmpeg-python`) strips the video track (`vn`), compresses the audio track into a lightweight mono 16 kHz `32k` MP3, and checks its size: if `<= 25 MB` it sends the single MP3 directly without chunking; **only if `> 25 MB`** it splits the MP3 into chunks, transcribes each via the STT adapter, and unifies text and shifted timestamps.
2. **Suggest topics**, only if the lesson stayed in a single auto topic.
3. **Summarise** the transcript.
4. **Draft answers** for questions not answered in class (stops at the first LLM failure).
5. **Focused summaries** for topics over the 30% confusion threshold, using the topic's part of the transcript when timings are known.

The final status is `done`, or `partial` (with the list of errors) if any step failed. `POST …/report/process` reruns the pipeline.

The report also includes a per-minute **reaction timeline** (share of checked-in students per kind and overall). **Peaks** are minutes with ≥ 15% overall that are local maxima, with at most 5. Each item is matched to a recording offset so the lecturer can jump to that point. Draft answers can be **approved** (optionally edited), **rejected**, set to **next lesson**, or reopened. Approved answers and **published** focused summaries appear on the student lesson page.

## 7. Homework pipeline (`routes/homework.py`, amended ADR-0005)

1. The lecturer creates an exercise: requirements, ≥ 1 criterion (one per line), deadline, solution text and/or solution file (PDF or image, extracted with `pypdf` + `PyMuPDF`/`pytesseract` OCR fallback).
2. Students upload **one PDF or image per student ID** before the deadline; scanned PDFs (< 20 extracted chars) and images run through `pytesseract` OCR (`extract_assignment_text`). The first upload returns a **receipt** required to replace or view the review.
3. After the deadline, the lecturer starts the **review**, which runs **once** (`running`/`done` cannot be started again). Each submission's text is **anonymised** (`[הוסר]` replaces student ID, unpadded ID, 7–9-digit numbers, emails, full name, and name parts ≥ 2 chars).
4. Each anonymised submission is reviewed against the requirements, criteria, the **lecturer's solution**, and up to **5 anonymised peer submissions**, generating a numeric **`score`** (`0–100`), per-criterion `met` / `partial` / `missing` feedback, **`peer_comparison_paragraph`**, and **`comparison_table`** comparing the student explicitly against the class average and best solutions.
5. Aggregate class statistics (`peer_stats`: `class_average`, `highest_score`, `lowest_score`, `total_reviewed`) plus per-submission `rank` and `percentile` are computed cleanly (completely replacing earlier generic `class_patterns`).
6. The lecturer can **edit** scores/feedback/comparisons or **hide** any submission before clicking **release**, making scores, ranks, reviews, and peer comparisons visible to students.

## 8. Live updates

All screens **poll** every 1–2 s. There are no WebSockets or SSE (ADR-0004):

- student: `GET /api/student/live` (with `X-Lesson-Token` if the student has one)
- lecturer: `GET /api/lecturer/live`, `GET /api/lecturer/broadcast`, `GET /api/lecturer/lessons/{id}/questions`
- projector: `GET /api/projector/state` and `qr.svg` (`Cache-Control: no-store`)

At classroom scale (a few hundred phones), polling a single SQLite file in WAL mode is enough.

## 9. Security

- **Lecturer key** (ADR-0002): every `/api/lecturer/*` and `/api/projector/*` call needs the key in the `?key=` query (the lecturer link) or the `X-Lecturer-Key` header. It is compared in constant time. The HTML pages themselves are public. Their API calls are not.
- `Referrer-Policy: no-referrer` keeps the key out of `Referer` headers. Other headers: `X-Content-Type-Options: nosniff` and `Permissions-Policy: microphone=(self), camera=()`.
- Students have no accounts. Participation is gated by the lesson token. Homework results are gated by the receipt.
- Uploads have size limits. Assignments are validated via PDF/image magic bytes (`%PDF`, PNG, JPEG, WEBP, BMP, TIFF). Recording file extensions are cleaned.

## 10. Hosting

- **HTTPS is required.** Browsers allow microphone access (`getUserMedia`) only in a secure context, with `localhost` as the only exception.
- The `Dockerfile` runs `uvicorn app.server:app` on `$PORT` with proxy headers enabled.
- `NOCHACH_DATA_DIR` (default `/data` in Docker) **must be on a persistent disk**. It holds the SQLite database, uploads and `lecturer_key.txt`. `render.yaml` mounts a disk at `/data`.
- Set `NOCHACH_PUBLIC_URL` to the public HTTPS URL so that QR codes and the start-up link are correct.
- Run a **single process/instance**, because SQLite is one file and there is one connection per process.

## 11. Configuration

| Variable | Default | Meaning |
|---|---|---|
| `NOCHACH_DATA_DIR` | `data` (`/data` in Docker) | Database, uploads, `lecturer_key.txt` |
| `NOCHACH_LECTURER_KEY` | generated, stored in `lecturer_key.txt` | Lecturer secret |
| `NOCHACH_PUBLIC_URL` | request base URL | Public base URL for QR codes and the start-up link |
| `NOCHACH_TZ` | `Asia/Jerusalem` | Time zone for exports |
| `NOCHACH_CAMPUS_NETWORKS` | empty (off) | Comma-separated CIDRs for campus Wi-Fi verification |
| `NOCHACH_TRUST_PROXY` | `0` (`1` in Docker) | Use `X-Forwarded-For` for the client IP |
| `NOCHACH_LLM_API_KEY` | empty → LLM features off | Key for the OpenAI-compatible chat endpoint |
| `NOCHACH_LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` | Gemini's OpenAI-compatible endpoint |
| `NOCHACH_LLM_MODEL` | `gemini-2.5-flash` | Chat model |
| `NOCHACH_STT_API_KEY` | empty → transcription off | Key for the OpenAI-compatible `/audio/transcriptions` endpoint |
| `NOCHACH_STT_BASE_URL` | `https://api.openai.com/v1` | STT endpoint |
| `NOCHACH_STT_MODEL` | `whisper-1` | STT model |

Without LLM or STT keys, the app falls back to `NullLLM` / `NullTranscriber`. Attendance, polls, reactions, topic confusion, questions (without clarification or grouping) and comments all still work. Report steps that need these services are marked `partial`.
