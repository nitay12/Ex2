"""SQLite storage. One file on disk, so data survives a server restart."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    expected_count INTEGER NOT NULL DEFAULT 0,
    duration_min INTEGER NOT NULL,
    secret BLOB NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    attendance_closes_at REAL NOT NULL,
    band TEXT NOT NULL DEFAULT 'high',
    band_switched_at REAL,
    qr_open INTEGER NOT NULL DEFAULT 0,
    slides_path TEXT,
    slides_text TEXT,
    slides_summary TEXT,
    slides_summary_published INTEGER NOT NULL DEFAULT 0,
    recording_path TEXT,
    recording_name TEXT,
    recording_type TEXT,
    recording_started_at REAL,
    report_status TEXT NOT NULL DEFAULT 'none',
    report_error TEXT,
    transcript_json TEXT,
    summary TEXT,
    questions_grouped_at REAL,
    grouping_status TEXT NOT NULL DEFAULT 'none',
    photo_count INTEGER,
    photo_at REAL
);

CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY,
    lesson_id INTEGER NOT NULL REFERENCES lessons(id),
    idx INTEGER NOT NULL,
    name TEXT NOT NULL,
    started_at REAL,
    ended_at REAL,
    auto INTEGER NOT NULL DEFAULT 0,       -- created because no topic was given
    suggested INTEGER NOT NULL DEFAULT 0,  -- suggested from the transcript
    alert_at REAL,                         -- first time confusion crossed 30%
    summary TEXT,
    summary_published INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS checkins (
    id INTEGER PRIMARY KEY,
    lesson_id INTEGER NOT NULL REFERENCES lessons(id),
    student_id TEXT NOT NULL,
    name TEXT NOT NULL,
    device_id TEXT NOT NULL,
    at REAL NOT NULL,
    method TEXT NOT NULL,
    late INTEGER NOT NULL DEFAULT 0,
    flags TEXT NOT NULL DEFAULT '[]',
    signal_db REAL,
    band TEXT,
    wifi INTEGER NOT NULL DEFAULT 0,
    UNIQUE (lesson_id, student_id)
);

CREATE TABLE IF NOT EXISTS checkin_events (
    id INTEGER PRIMARY KEY,
    lesson_id INTEGER NOT NULL,
    band TEXT NOT NULL,
    kind TEXT NOT NULL,
    device_id TEXT NOT NULL,
    at REAL NOT NULL
);

-- Lesson tokens hold no identity and no timestamp; WITHOUT ROWID so the
-- physical order follows the random token, not insertion order (ADR-0003).
CREATE TABLE IF NOT EXISTS lesson_tokens (
    token TEXT PRIMARY KEY,
    lesson_id INTEGER NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS qr_tickets (
    ticket TEXT PRIMARY KEY,
    lesson_id INTEGER NOT NULL,
    expires_at REAL NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS polls (
    id INTEGER PRIMARY KEY,
    lesson_id INTEGER NOT NULL,
    topic_id INTEGER,
    question TEXT NOT NULL DEFAULT '',
    options_json TEXT NOT NULL DEFAULT '{}',
    root_id INTEGER,
    round INTEGER NOT NULL DEFAULT 1,
    opened_at REAL NOT NULL,
    closed_at REAL,
    revealed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS poll_answers (
    poll_id INTEGER NOT NULL,
    token TEXT NOT NULL,
    choice TEXT NOT NULL,
    confidence TEXT,
    PRIMARY KEY (poll_id, token)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS reactions (
    lesson_id INTEGER NOT NULL,
    token TEXT NOT NULL,
    kind TEXT NOT NULL,
    minute INTEGER NOT NULL,
    at REAL NOT NULL,
    topic_id INTEGER,
    PRIMARY KEY (lesson_id, token, kind, minute)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS topic_confusion (
    topic_id INTEGER NOT NULL,
    token TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (topic_id, token)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    lesson_id INTEGER NOT NULL,
    topic_id INTEGER,
    text TEXT NOT NULL,
    at REAL NOT NULL,
    answered_in_class INTEGER NOT NULL DEFAULT 0,
    group_label TEXT,
    grouped INTEGER NOT NULL DEFAULT 0,
    clarification TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    draft TEXT,
    answer TEXT
);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY,
    lesson_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    at REAL NOT NULL,
    client_id TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_comments_client
    ON comments(lesson_id, client_id) WHERE client_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS exercises (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    requirements TEXT NOT NULL DEFAULT '',
    criteria_json TEXT NOT NULL DEFAULT '[]',
    deadline REAL NOT NULL,
    solution_text TEXT NOT NULL DEFAULT '',
    solution_path TEXT,
    created_at REAL NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'none',
    review_error TEXT,
    patterns_json TEXT,
    peer_stats_json TEXT,
    released INTEGER NOT NULL DEFAULT 0,
    released_at REAL
);

CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY,
    exercise_id INTEGER NOT NULL,
    student_id TEXT NOT NULL,
    name TEXT NOT NULL,
    receipt TEXT NOT NULL,
    file_path TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'application/pdf',
    text TEXT NOT NULL DEFAULT '',
    uploaded_at REAL NOT NULL,
    review_json TEXT,
    hidden INTEGER NOT NULL DEFAULT 0,
    edited INTEGER NOT NULL DEFAULT 0,
    UNIQUE (exercise_id, student_id)
);

CREATE TABLE IF NOT EXISTS lesson_roster (
    id INTEGER PRIMARY KEY,
    lesson_id INTEGER NOT NULL REFERENCES lessons(id),
    student_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    added_at REAL NOT NULL
);
"""


class Database:
    """Thin thread-safe wrapper around one SQLite connection."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(SCHEMA)
            self._migrate()

    def _migrate(self) -> None:
        migrations = (
            ("polls", "options_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("comments", "client_id", "TEXT"),
            ("exercises", "peer_stats_json", "TEXT"),
            ("submissions", "mime_type", "TEXT NOT NULL DEFAULT 'application/pdf'"),
            ("lessons", "photo_count", "INTEGER"),
            ("lessons", "photo_at", "REAL"),
            ("lessons", "slides_summary", "TEXT"),
            ("lessons", "slides_summary_published", "INTEGER NOT NULL DEFAULT 0"),
        )
        for table, col, ddl in migrations:
            cols = {r["name"] for r in self._conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if col not in cols:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """Run several statements atomically."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def one(self, sql: str, params: tuple | dict = ()) -> dict | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, params: tuple | dict = ()) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def scalar(self, sql: str, params: tuple | dict = ()) -> Any:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return row[0] if row else None
