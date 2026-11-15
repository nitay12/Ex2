# ADR-0004: Python FastAPI, SQLite, Plain HTML/JS, and Polling

**Status:** Accepted

## Context
A classroom tool must be simple to deploy on a single HTTPS host, survive server restarts, remain straightforward to test via HTTP with an injectable clock and fake adapters, and require no build toolchain.

## Decision
- **Backend:** Python with FastAPI (`app/`), single process, `uvicorn app.server:app`.
- **Persistence:** SQLite in WAL mode stored on a persistent disk (`NOCHACH_DATA_DIR/nochach.sqlite3`), with uploaded slides, recordings, and homework PDFs in `NOCHACH_DATA_DIR/uploads/`.
- **Frontend:** Plain static HTML, CSS, and vanilla ES6 JS (`app/static/`), Hebrew RTL (`dir="rtl"`), zero frontend frameworks or bundlers.
- **Live updates:** Simple 1–2 s HTTP polling (`GET /api/student/live`, `GET /api/lecturer/live`, `GET /api/lecturer/broadcast`, `GET /api/projector/state`) instead of WebSockets or SSE.
- **Adapters:** LLM and STT sit behind small interfaces (`app/adapters/llm.py`, `app/adapters/transcription.py`) defaulting to OpenAI-compatible HTTP endpoints or `Null*` fallbacks when unconfigured.

## Consequences
- Minimal dependencies, fast startup, no Node/webpack build step, and clean single-seam HTTP testing with FastAPI `TestClient`, fresh SQLite per test, `FakeClock`, and fake adapters.
- Must run as a single instance/worker because SQLite lives on local disk with one connection wrapper per process.
- Polling every 1–2 s introduces up to ~2 s UI latency, which is acceptable at classroom scale (hundreds of phones).
