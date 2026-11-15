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
