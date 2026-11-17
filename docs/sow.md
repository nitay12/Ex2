# Statement of Work (SoW) – נוכח (Nochach) Teaching & Classroom Interaction Platform

**Assignment:** Ex2 – Vibe Coding & Deep Designing (`I2SE_Exe2`)  
**Product Name:** נוכח ("Present" / Nochach)

---

## 1. Project Purpose & Scope
This Statement of Work defines the design, documentation, and working demo implementation of **נוכח (Nochach)**, a KISS (Keep It Simple, Stupid), zero-install, web-based classroom attendance, live participation, post-class video analytics, and AI homework evaluation system built with Python FastAPI, SQLite, and vanilla HTML/CSS/JavaScript.

### In Scope
1. **Student Smartphone Web App (`/`, `/diag`)**: One-time Israeli ID and name setup stored locally, one-tap near-ultrasonic check-in with rotating QR fallback, live custom-option KISS polls, anonymous reactions and topic confusion alerts, live anonymous Q&A with instant LLM clarifications, **offline-capable feedback comments backed by Service Worker (`/sw.js`) and IndexedDB (`nochach_offline`)**, past lesson summaries, and PDF/image homework submission with peer-comparison review viewing.
2. **Lecturer Dashboard & Projector (`/lecturer`, `/projector`, `/lecturer/report`, `/lecturer/homework`)**: Private key-authenticated dashboard (`ADR-0002`), live acoustic transmitter, attendance monitor with `late_code` / `shared_device` flags, online attendance sheet + offline CSV (UTF-8 BOM) and multi-sheet RTL XLSX export, custom-option polls + reveal-to-projector, background **FFmpeg (`ffmpeg-python`) video/audio extraction, compression, and conditional `> 25 MB` Whisper chunking**, and **OCR-enabled (`pytesseract` + `PyMuPDF` + `Pillow`) homework evaluation** with numeric scores, class rankings, and explicit peer comparison paragraphs/tables.
3. **Engineering Documentation Suite**: README, SoW, SRS, Use Cases, Component Architecture, Low-Level UML Class & Sequence Diagrams (Mermaid), Testing Strategy, Glossary, Design Specification, and Architecture Decision Records (`docs/adr/`).

### Out of Scope / Exclusions
- No integration with external LMS or video conferencing platforms (Moodle, Zoom, Google Meet, Google Classroom, or university SSO/LDAP portals).
- No pre-imported university portal sync or user accounts/passwords (`ADR-0002` — optional CSV/XLSX class roster upload is supported per lesson).
- No facial recognition or live browser webcam streaming (`Permissions-Policy: camera=()`; classroom photo counting uses uploaded image files and generic YOLO `"person"` object detection only).
- Designed for single-host / single-worker deployment tailored cleanly to a live **10-minute demo**.

---

## 2. Deliverables

| # | Deliverable | Location |
|---|---|---|
| 1 | Problem Definition, Scope & Quick Start | [`README.md`](../README.md) |
| 2 | Statement of Work | [`docs/sow.md`](sow.md) |
| 3 | Software Requirements Specification | [`docs/srs.md`](srs.md) |
| 4 | Technical Tools Evaluation Report | [`docs/tools-report.md`](tools-report.md) |
| 5 | Client Use Cases (Student & Lecturer) | [`docs/use-cases.md`](use-cases.md) |
| 6 | Architecture, Components & Mermaid UML Diagrams | [`docs/architecture.md`](architecture.md) |
| 7 | Testing Strategy & Automated Suite | [`docs/testing-strategy.md`](testing-strategy.md), [`tests/`](../tests/) |
| 8 | Assignment Conclusion & Results | [`docs/conclusion.md`](conclusion.md) |
| 9 | Working Web App Demo (Backend & Frontend) | [`app/`](../app/) |
| 10 | Domain Glossary, Design Spec & ADRs | [`GLOSSARY.md`](../GLOSSARY.md), [`docs/design.md`](design.md), [`docs/adr/`](adr/) |

---

## 3. Architectural Amendments & Governance
Per [`docs/agents/domain.md`](agents/domain.md), two earlier ADR constraints were explicitly reopened and amended in this scope:
- **ADR-0003 (Amended):** Past-class comments remain permanently open across subsequent lessons and may be submitted using either a session `X-Lesson-Token` or a verified checked-in `student_id` (enabling offline IndexedDB + Service Worker sync while still storing zero identity in `comments`).
- **ADR-0005 (Superseded/Amended):** Homework reviews replace generic `class_patterns` with numeric scores (`0–100`), class rankings/averages (`peer_stats`), OCR support for scans/images, and explicit peer comparison paragraphs and tables comparing each student against average and top class solutions.

---

## 4. Assumptions & Acceptance Criteria
- **HTTPS Context:** Physical smartphone microphone check-in and Service Worker registration require `https://` or `http://localhost`.
- **Media / OCR Binaries:** `ffmpeg` (`ffprobe`) and `tesseract-ocr` (`heb+eng`) must exist on system `PATH` for live video transcoding and OCR; `Dockerfile` provisions both automatically, while tests verify boundaries cleanly using `FakeLLM`, `FakeTranscriber`, and mocked/temporary media fixtures.
- **10-Minute Demo Readiness:** Local startup (`uvicorn app.server:app`), attendance check-in + XLSX export, offline comment queueing/sync, custom poll broadcast, >25 MB FFmpeg branching, and OCR homework comparison run cleanly end-to-end.
