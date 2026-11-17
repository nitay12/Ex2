# Software Architecture & UML Diagrams – נוכח (Nochach)

## 1. Software Components

| Layer | Module / File | Responsibility |
|---|---|---|
| **App Entry & Config** | `app/main.py`, `app/server.py`, `app/config.py`, `app/clock.py` | FastAPI app factory, security headers, env settings, injectable clock (`Clock` / `FakeClock`), root `/sw.js` mount |
| **Core Context & DB** | `app/context.py`, `app/db.py`, `app/totp.py` | Auth dependencies (`require_lecturer`, `require_token`), Israeli ID Luhn-style check, campus IP match, WAL SQLite wrapper + schema migrations, HMAC-SHA1 TOTP |
| **Media, Vision & OCR** | `app/media.py`, `app/vision.py`, `app/files.py` | `FFmpegMediaProcessor` (extract audio -> compress MP3 -> conditional `> 25 MB` split -> unify), `YOLOPersonDetector` (generic COCO class 0 person counting), `read_image_upload`, `parse_roster_upload` (CSV/XLSX class lists), `read_assignment_upload`, `PyMuPDF` + `pytesseract` OCR |
| **External Adapters** | `app/adapters/llm.py`, `app/adapters/transcription.py` | Protocol interfaces (`LLM`, `Transcriber`) + OpenAI-compatible HTTP implementations + `NullLLM`/`NullTranscriber` fallbacks |
| **API Routers** | `app/routes/{lessons,checkin,interact,report,homework,export,projector}.py`, `app/live.py` | REST endpoints (including `/roster` upload/clear), background report/review pipelines, `match_lesson_roster` live read models, CSV/XLSX generators (with absent roster rows) |
| **Client PWA & UI** | `app/static/{student,lecturer,projector,report,homework,diag}.html/.js`, `app/static/modem.js`, `app/static/offline.js`, `app/static/sw.js` | Hebrew RTL vanilla JS pages, Web Audio MFSK modem, Service Worker cache + IndexedDB offline comment sync |

---

## 2. Low-Level Class Diagram (Backend, Adapters & Client Offline Queue)

```mermaid
classDiagram
    class Settings {
        +Path data_dir
        +str lecturer_key
        +str public_base_url
        +str timezone
        +list campus_networks
        +bool trust_proxy
        +int max_upload_mb
        +int max_pdf_mb
        +from_env() Settings
    }

    class Database {
        -str path
        -Connection _conn
        -RLock _lock
        +execute(sql, params) Cursor
        +one(sql, params) dict
        +all(sql, params) list
        +scalar(sql, params) Any
        +tx() Iterator
        -_migrate() None
    }

    class Clock {
        +now() float
    }

    class Ctx {
        +Settings settings
        +Database db
        +Clock clock
        +LLM llm
        +Transcriber transcriber
        +MediaProcessor media
        +Callable ocr
        +PersonDetector detector
        +now() float
    }

    class PersonDetector {
        <<interface>>
        +count_people(image_bytes) dict
    }

    class YOLOPersonDetector {
        +str weights
        +float conf
        +count_people(image_bytes) dict
    }

    class MediaProcessor {
        <<interface>>
        +transcribe_recording(src_path, transcribe_fn) dict
    }

    class FFmpegMediaProcessor {
        +int threshold_bytes
        +int chunk_target_bytes
        +transcribe_recording(src_path, transcribe_fn) dict
    }

    class PassthroughMediaProcessor {
        +transcribe_recording(src_path, transcribe_fn) dict
    }

    class LLM {
        <<interface>>
        +clarify(question, topic, context) str
        +group_questions(questions) list
        +summarize(transcript, topics) str
        +suggest_topics(segments) list
        +draft_answer(question, transcript, slides) str
        +topic_summary(topic, transcript, slides) str
        +review_submission(requirements, criteria, solution, submission, peers) dict
    }

    class OpenAICompatibleLLM {
        +str api_key
        +str base_url
        +str model
        +from_env() OpenAICompatibleLLM
        +review_submission(requirements, criteria, solution, submission, peers) dict
    }

    class Transcriber {
        <<interface>>
        +transcribe(path) dict
    }

    class OpenAICompatibleTranscriber {
        +str api_key
        +str base_url
        +str model
        +str language
        +from_env() OpenAICompatibleTranscriber
        +transcribe(path) dict
    }

    class NochachOffline {
        +init() Promise
        +queueComment(entry) Promise
        +listQueuedComments(lessonId) Promise
        +flushCommentQueue() Promise
    }

    Ctx --> Settings
    Ctx --> Database
    Ctx --> Clock
    Ctx --> LLM
    Ctx --> Transcriber
    Ctx --> MediaProcessor
    Ctx --> PersonDetector
    PersonDetector <|.. YOLOPersonDetector
    MediaProcessor <|.. FFmpegMediaProcessor
    MediaProcessor <|.. PassthroughMediaProcessor
    LLM <|.. OpenAICompatibleLLM
    Transcriber <|.. OpenAICompatibleTranscriber
```

---

## 3. Sequence Diagrams

### 3.1 Acoustic Check-in, QR Fallback & Custom-Option KISS Polls

```mermaid
sequenceDiagram
    actor Lecturer
    actor Student
    participant LUI as "Lecturer Dashboard"
    participant API as "FastAPI Backend"
    participant SUI as "Student App"
    participant Proj as "Projector View"

    Lecturer->>LUI: Start lesson + open Poll with options A..D
    LUI->>API: POST /api/lecturer/lessons
    LUI->>API: POST /api/lecturer/lessons/{id}/polls (question, options)
    API-->>LUI: poll rounds + current_id
    LUI->>LUI: AcousticTransmitter broadcasts TOTP over MFSK

    Student->>SUI: Tap I am here
    SUI->>SUI: AcousticReceiver decodes 6-digit code
    SUI->>API: POST /api/checkin (code, student_id, device_id)
    API-->>SUI: anonymous X-Lesson-Token

    loop Every 1.5s
        SUI->>API: GET /api/student/live (X-Lesson-Token)
        API-->>SUI: active poll with custom options A..D
    end

    Student->>SUI: Select option + confidence
    SUI->>API: POST /api/polls/{poll_id}/answer
    Lecturer->>API: POST /api/lecturer/polls/{poll_id}/reveal
    Proj->>API: GET /api/projector/state
    API-->>Proj: mode=poll with custom option texts + counts
```

### 3.2 Real-Time & Offline Comments (`Service Worker + IndexedDB`)

```mermaid
sequenceDiagram
    actor Student
    participant UI as "Student Browser (student.js)"
    participant IDB as "IndexedDB (nochach_offline)"
    participant SW as "Service Worker (/sw.js)"
    participant API as "FastAPI (/api/lessons/{id}/comments)"

    Note over Student,UI: Network offline (even after newer class started)
    Student->>UI: Submit comment for Lesson 1
    UI->>IDB: queueComment(client_id, lesson_id=1, student_id, text)
    UI-->>Student: Saved locally (pending sync)

    Note over UI,API: Connection restored (online event or Background Sync)
    alt Browser online handler
        UI->>IDB: listQueuedComments()
        UI->>API: POST /api/lessons/1/comments (student_id, client_id, text)
    else Background Sync tag nochach-sync-comments
        SW->>IDB: getAll()
        SW->>API: POST /api/lessons/1/comments (student_id, client_id, text)
    end

    API->>API: Verify token OR student_id in checkins(lesson_id=1)
    API->>API: INSERT OR IGNORE into comments (no student_id stored)
    API-->>UI: 200 saved=true
    UI->>IDB: removeQueuedComment(client_id)
```

### 3.3 ML Class Video Summary (`FFmpeg` Compression & Conditional `> 25 MB` Chunking)

```mermaid
sequenceDiagram
    actor Lecturer
    participant API as "report.py"
    participant Media as "FFmpegMediaProcessor"
    participant STT as "OpenAICompatibleTranscriber"
    participant LLM as "OpenAICompatibleLLM"

    Lecturer->>API: POST /api/lecturer/lessons/{id}/recording (MP4 video)
    API-->>Lecturer: 200 report_status=processing
    API->>Media: background process_report -> transcribe_recording(src)
    Media->>Media: ffmpeg strip video + compress to mono 16kHz 32k MP3

    alt compressed audio <= 25 MB
        Media->>STT: transcribe(audio.mp3) once (NO chunking)
        STT-->>Media: transcript + segments
    else compressed audio > 25 MB
        Media->>Media: ffmpeg.probe duration + split_audio_chunks
        loop For each chunk < 25 MB
            Media->>STT: transcribe(chunk_i.mp3)
            STT-->>Media: partial transcript + local segments
        end
        Media->>Media: unify_transcripts (shift timestamps + join text)
    end

    API->>LLM: summarize(transcript, topics) + draft_answer + topic_summary
    API->>API: store report_status=done + reaction timeline peaks
```

### 3.4 OCR & LLM Homework Review with Explicit Peer Comparison

```mermaid
sequenceDiagram
    actor Student
    actor Lecturer
    participant Files as "files.py (pypdf / PyMuPDF / pytesseract)"
    participant HW as "homework.py"
    participant LLM as "OpenAICompatibleLLM"

    Student->>HW: POST /api/exercises/{id}/submission (PDF / PNG / JPG)
    HW->>Files: extract_assignment_text(bytes, mime_type)
    alt Digital PDF (>= 20 chars)
        Files-->>HW: pypdf text
    else Image or Scanned PDF
        Files->>Files: PyMuPDF render pages + pytesseract OCR (heb+eng)
        Files-->>HW: OCR extracted text
    end
    HW-->>Student: receipt token

    Note over Lecturer,HW: After deadline
    Lecturer->>HW: POST /api/lecturer/exercises/{id}/review
    HW->>HW: anonymize(text, student_id, name) -> [הוסר]
    loop Each submission
        HW->>LLM: review_submission(solution, anon_sub, anon_peers)
        LLM-->>HW: score, criteria, peer_comparison_paragraph, comparison_table
    end
    HW->>HW: _attach_peer_stats (class_average, highest_score, rank, percentile)
    Lecturer->>HW: POST /api/lecturer/exercises/{id}/release
    Student->>HW: GET /api/exercises/{id}/mine?receipt=...
    HW-->>Student: score, rank, peer_stats, peer_comparison_paragraph, comparison_table
```
