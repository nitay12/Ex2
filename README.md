<<<<<<< HEAD
אפליקציית נוכחות, משוב אנונימי, דוחות שיעור וסקירת מטלות מבוססת-בינה-מלאכותית להרצאות באוניברסיטה — ללא התקנה וללא חשבונות.

# נוכח (Nochach – "Present")

A web-based classroom attendance and anonymous student feedback platform.

- **Sound check-in:** The lecturer's laptop broadcasts a 30 s rotating 6-digit TOTP code over near-ultrasonic MFSK tones (`18–19.65 kHz`, auto-shifting to `16–17.65 kHz` if >40% errors/flags occur). Student phones listen locally with Web Audio `AnalyserNode` (never recording), get an anonymous **lesson token**, and optionally verify campus Wi-Fi egress IP.
- **QR fallback & projector view:** Separate `/projector` page displays only rotating 5 s QR codes (manually toggled or auto-shown 5 min before planned end) and revealed polls — never attendance, flags, or questions.
- **Live participation:** Quick polls (`A–D` + confidence + "Ask again" rounds), 1-minute reactions (`confused`, `slower`, `example` with >15% highlight), topic-specific confusion tracking (>30% lecturer alert), live anonymous questions with instant private LLM clarification and ~60 s grouping, and post-lesson comments until the next lesson starts.
- **Lesson report:** Recording + optional slides PDF upload, background Hebrew transcription and LLM summary, reaction timeline with clickable recording peaks, suggested topics (when Next Topic wasn't pressed), draft answers (approve/edit/reject/defer), and published focused summaries for topics >30% confusion.
- **Homework review:** Exercises with requirements, criteria, deadline, and lecturer solution; one PDF per student ID; anonymised LLM review against the lecturer's solution and 3 random class peers; per-criterion class patterns; lecturer edit/hide; explicit **advisory-only** release (no grades, no rankings).
- **Exports:** Live attendance table, per-lesson CSV (UTF-8 BOM), and multi-sheet RTL XLSX workbook.

---

## Quick Start (Local)

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.server:app --reload
```

### Linux / macOS
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.server:app --reload
```

On startup, the server logs the private lecturer link (key is auto-generated and saved in `data/lecturer_key.txt` if `NOCHACH_LECTURER_KEY` is unset):
```
WARNING:  Lecturer link (keep private): http://localhost:8000/lecturer?key=<KEY>
```

> **Microphone note:** Browsers allow `getUserMedia` only on `https://` or `http://localhost`. Use HTTPS when testing from mobile phones.

---

## Pages

| Path | Audience | Purpose |
|---|---|---|
| `/` | Student | First-time ID/name setup, sound & QR check-in, live polls/reactions/topic confusion/questions, comments, past lesson answers & summaries, homework upload & advisory review |
| `/diag` | Student | Hidden diagnostics screen with live dual-band signal meter (`high` / `low`), SNR, sample rate, and decoded symbol monitor |
| `/lecturer?key=<KEY>` | Lecturer | Lesson setup, live broadcast control, Next Topic, attendance progress & flags, live table, CSV/XLSX export, QR/band toggles, quick polls, grouped questions, comments |
| `/lecturer/report?key=<KEY>&lesson=<ID>` | Lecturer | Recording/slides upload, HTML5 media player linked to reaction timeline peaks, suggested topics, draft answer review, focused topic summaries |
| `/lecturer/homework?key=<KEY>` | Lecturer | Create exercises, view submissions, run one-time anonymised review, edit/hide reviews and class patterns, release advisory feedback |
| `/projector?key=<KEY>` | Projector | Safe public screen: shows only the rotating QR fallback or revealed poll rounds |

---

## Running Tests

```bash
.\.venv\Scripts\python.exe -m pytest -q   # Windows
pytest -q                                  # Linux/macOS
```

All tests drive the FastAPI app through its HTTP API with a fresh SQLite DB, `FakeClock`, and fake LLM/STT adapters.

---

## Deployment (Docker / HTTPS)

`Dockerfile` and `render.yaml` run a single `uvicorn app.server:app` worker behind an HTTPS proxy with persistent storage mounted at `/data`:

```bash
docker build -t nochach .
docker run -p 8000:8000 -v nochach_data:/data \
  -e NOCHACH_PUBLIC_URL=https://nochach.example.com \
  -e NOCHACH_LLM_API_KEY=... \
  -e NOCHACH_STT_API_KEY=... \
  nochach
```

Run only **one process/instance** (`--workers 1`) because SQLite is stored in a single file on disk.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `NOCHACH_DATA_DIR` | `data` (`/data` in Docker) | Directory for `nochach.sqlite3`, `uploads/`, and `lecturer_key.txt` |
| `NOCHACH_LECTURER_KEY` | Auto-generated in `lecturer_key.txt` | Secret key protecting `/api/lecturer/*` and `/api/projector/*` |
| `NOCHACH_PUBLIC_URL` | Request base URL | Public HTTPS base URL embedded in QR codes and startup link |
| `NOCHACH_TZ` | `Asia/Jerusalem` | Timezone for exported timestamps and Excel sheet dates |
| `NOCHACH_CAMPUS_NETWORKS` | *(empty — disabled)* | Comma-separated CIDRs of campus Wi-Fi egress ranges |
| `NOCHACH_TRUST_PROXY` | `0` (`1` in Docker) | Read client IP from `X-Forwarded-For` behind TLS proxy |
| `NOCHACH_LLM_API_KEY` | *(empty — LLM off)* | API key for OpenAI-compatible chat endpoint |
| `NOCHACH_LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` | Base URL for OpenAI-compatible chat completions |
| `NOCHACH_LLM_MODEL` | `gemini-2.5-flash` | LLM model name |
| `NOCHACH_STT_API_KEY` | *(empty — STT off)* | API key for OpenAI-compatible `/audio/transcriptions` endpoint |
| `NOCHACH_STT_BASE_URL` | `https://api.openai.com/v1` | Base URL for speech-to-text endpoint |
| `NOCHACH_STT_MODEL` | `whisper-1` | Speech-to-text model name |

---

## Project Layout

```
app/
  adapters/       LLM and transcription interfaces + OpenAI-compatible / Null clients
  routes/         FastAPI routers (lessons, checkin, interact, report, homework, export, projector)
  static/         Hebrew RTL HTML/CSS/JS pages and Web Audio MFSK acoustic modem
  clock.py        Injectable Clock / FakeClock
  config.py       Environment settings & domain constants
  context.py      Auth, Israeli ID validator, campus IP check, shared state helpers
  db.py           SQLite schema & thread-safe connection wrapper
  files.py        Upload helpers & PDF text extraction
  live.py         Shared live read models (polls, reactions, topic confusion)
  main.py         FastAPI app factory & security headers
  server.py       Production entrypoint
  totp.py         HOTP/TOTP class code & short QR code generator
docs/
  adr/            Architecture Decision Records (0001–0005)
  design.md       System architecture and detailed specification
  manual-checklist.md
tests/            HTTP API integration tests (pytest + FakeClock + fake adapters)
```
=======
# Present (נוכח) - Smart Academic Attendance & Feedback

**Present (נוכח)** is a zero-installation, account-free web application designed to solve the challenges of large-scale university lectures. It provides seamless acoustic-based attendance, real-time anonymous feedback, and AI-driven post-lesson insights and homework reviews, all while prioritizing student privacy.

## ✨ Core Features

* **Acoustic Attendance (No Cheating):** Uses near-ultrasonic, rotating sound tones (MFSK at 18kHz) broadcasted from the lecturer's laptop to check students in automatically. Automatically falls back to 16kHz if over 40% of the class experiences reception issues.
* **Campus Wi-Fi Verification:** Cross-references check-ins with the university's IP ranges to reduce false flags and ensure physical presence.
* **Zero Setup for Students:** No accounts, no app downloads. Just a URL.
* **Anonymous Live Interaction:** Students receive a temporary token to participate in polls, signal confusion ("Too fast", "Didn't understand"), and ask questions without exposing their identity.
* **AI-Powered Live Clarifications:** An integrated LLM intercepts student questions and privately offers instant clarifications based on recent lecture topics to reduce the lecturer's load.
* **Smart Lesson Reports:** AI transcriptions generate timelines of peak confusion. If over 30% of the class flags a specific topic, the LLM generates a focused summary for the students.
* **Formative Homework Reviews:** Students submit PDFs. The LLM compares submissions against the lecturer's solution and 3 random class submissions to provide constructive, non-graded feedback and class-wide pattern insights.

## 🛠️ Architecture & Tech Stack

* **Backend:** Python 3, FastAPI, SQLite (WAL mode).
* **Frontend:** Pure HTML/CSS/JS (Vanilla, No frameworks). Hebrew Native (RTL).
* **Communication:** HTTP Polling (every 1-2 seconds).
* **LLM & STT:** Pluggable adapters (`llm.py`, `transcription.py`) for AI services.

## 🚀 Installation & Setup (For Server Admins / Lecturers)

### Prerequisites

* Python 3.9+
* Standard web server environment with **HTTPS** (Crucial: Browsers require HTTPS to allow microphone access for the acoustic modem).

### 1. Clone & Install

```bash
git clone <repository_url>
cd present
python -m venv .venv
source .venv/bin/activate  # On Windows: .\.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configuration (Environment Variables)

The system relies on a few critical environment variables. These are managed via `context.py` / `config.py`. Set these in your deployment environment (or a `.env` file):

* `NOCHACH_CAMPUS_NETWORKS`: The CIDR block of your campus Wi-Fi (e.g., `132.69.0.0/16`). Used to silently verify student presence.
* `NOCHACH_LLM_API_KEY`: API key for the LLM provider (for question grouping, homework review, and summaries).
* `NOCHACH_STT_API_KEY`: API key for the Speech-to-Text provider (for lesson transcriptions).
* *Lecturer Private Key*: (Refer to your `config.py` for the exact variable name) Used to generate the private access link for the dashboard.

### 3. Running the Server

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```
*Note: In production, deploy behind a reverse proxy (like Nginx) with SSL certificates.*

## 👨‍🏫 Lecturer Guide

### Starting a Lesson

1. Navigate to your **Private Lecturer Link** (Do not share this link with students).
2. Click **Start Lesson**.
3. Enter the Lesson Title, Expected Number of Students, and (optionally) the Topics you plan to cover.
4. Once started, the **Acoustic Broadcast** will begin automatically from your laptop speakers. Keep your volume up.

### Dashboard vs. Projector View

* **Lecturer Dashboard:** This is your private control center. Here you see live attendance, suspicious flags, incoming anonymous questions, and poll controls.
* **Projector View:** Click the "Open Projector View" button and drag this new tab to the classroom projector. It is completely isolated and safe. It will only show the QR Fallback code (which rotates every 5 seconds) and Poll results *only when you explicitly choose to reveal them*.

### Live Interactions

* **Next Topic:** Click "Next Topic" as you transition through the lecture. This anchors student feedback to the correct subject.
* **Confusion Alerts:** If >30% of the checked-in students click "Didn't Understand" for the current topic, you will get a prominent alert on your dashboard to revisit the material.
* **Live Questions:** The LLM will group similar incoming questions every ~60 seconds. You can mark questions as "Answered in Class".

### Ending the Lesson & Reports

1. Click **End Lesson**. The QR fallback will automatically show on the projector 5 minutes before the scheduled end time.
2. **Generate Report:** Upload the audio/video recording of the class and your PDF slides. The AI will transcribe the audio, map out confusion peaks, and draft answers for any questions you missed.
3. **Review Answers:** Approve, edit, or reject the AI-drafted answers before they are published to the students' portal.

### Homework Management

1. Create an exercise with requirements, criteria, a deadline, and **upload your solution PDF**.
2. After the deadline passes, click **Start Review**.
3. The LLM will anonymize submissions, compare them against your solution and peer submissions, and generate feedback.
4. Review the AI's feedback and click **Release to Students** when ready.

## 🎓 Student Guide

### First-Time Setup

1. Connect to the **Campus Wi-Fi** (Recommended for smoother check-in).
2. Navigate to the app URL provided by the university.
3. Enter your **Student ID** and **Name**. This is saved locally on your device; you will not need to enter it again.

### Checking In

1. Make sure the lecturer has started the lesson.
2. Click **"I'm Here"**.
3. Your phone will prompt you for microphone access. **The app only listens for a specific ultrasonic frequency; it never records or stores your voice.**
4. Keep your screen on. Within seconds, you will see a "Checked In" success screen.
5. *Troubleshooting:* If your phone cannot hear the sound (or if the mic is broken), look at the classroom projector and click "Ask for QR" on your phone to scan the fallback code.

### During the Lesson (Anonymous Participation)

Once checked in, you receive a temporary, anonymous token. The lecturer will not know your identity when you use these features:

* **Reactions:** Tap "Didn't understand", "Slower", or "Example".
* **Topic Tracking:** You will see the current topic being taught. You can mark specific topics as confusing.
* **Questions:** Type a question. The AI might instantly reply with a hint (e.g., "Did you mean X? It was on the previous slide"). If not, it goes securely to the lecturer's private screen.
* **Polls:** When the lecturer starts a poll, it will automatically pop up on your screen. Select your answer (A-D) and your confidence level. You can change your answer until the poll is closed.

### After the Lesson (Study & Homework)

* **Lesson Summaries:** Visit the app after class to see the lecturer's approved answers to class questions. If a topic was particularly hard for the class (>30% confusion), you will find a special AI-generated summary for that topic.
* **Homework Submission:** Upload your PDF via the app using just your Student ID. You can replace the file anytime before the deadline.
* **Feedback:** Once the lecturer releases the reviews, you will get detailed, formative feedback showing how you can improve based on the lecturer's criteria and general class patterns. There are no grades or rankings.

## 🧪 Testing

To run the automated test suite (which uses a mocked LLM, mocked Transcriber, and a fake injectable clock):

```bash
pytest -q
```
*Tests cover HTTP APIs, DB operations, timing mechanisms (grace periods, windows), and interaction flows without requiring a real browser or microphone.*
>>>>>>> 7d7b69d513cfcdb4b74ac8b2f470c2162df5a54e
