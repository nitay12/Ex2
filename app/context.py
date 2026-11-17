"""Shared application context, auth dependencies and small domain helpers."""
from __future__ import annotations

import hmac
import ipaddress
import json
import re
import secrets
from dataclasses import dataclass
from typing import Any, Callable

from fastapi import Depends, Header, HTTPException, Query, Request

from .adapters.llm import LLM
from .adapters.transcription import Transcriber
from .clock import Clock
from .config import Settings
from .db import Database
from .media import MediaProcessor
from .vision import PersonDetector


@dataclass
class Ctx:
    settings: Settings
    db: Database
    clock: Clock
    llm: LLM
    transcriber: Transcriber
    media: MediaProcessor
    ocr: Callable[[Any], str] | None = None
    detector: PersonDetector | None = None

    def now(self) -> float:
        return self.clock.now()


def get_ctx(request: Request) -> Ctx:
    return request.app.state.ctx


# --------------------------------------------------------------------------- auth

def require_lecturer(
    request: Request,
    x_lecturer_key: str | None = Header(default=None),
    key: str | None = Query(default=None),
) -> Ctx:
    ctx = get_ctx(request)
    supplied = x_lecturer_key or key or ""
    if not supplied or not hmac.compare_digest(supplied, ctx.settings.lecturer_key):
        raise HTTPException(status_code=401, detail="lecturer key required")
    return ctx


@dataclass
class TokenInfo:
    token: str
    lesson_id: int


def require_token(
    ctx: Ctx = Depends(get_ctx),
    x_lesson_token: str | None = Header(default=None),
) -> TokenInfo:
    """Anonymous lesson token issued at check-in (ADR-0003)."""
    token = (x_lesson_token or "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="check in first")
    row = ctx.db.one("SELECT lesson_id FROM lesson_tokens WHERE token=?", (token,))
    if not row:
        raise HTTPException(status_code=401, detail="unknown lesson token")
    return TokenInfo(token, row["lesson_id"])


# ------------------------------------------------------------------- validation

def normalize_student_id(raw: str) -> str | None:
    """Israeli ID (Teudat Zehut) with check digit; returns the 9-digit form or None."""
    s = re.sub(r"\D", "", raw or "")
    if not (5 <= len(s) <= 9) or len((raw or "").strip()) != len(s):
        return None
    s = s.zfill(9)
    total = 0
    for i, ch in enumerate(s):
        d = int(ch) * (1 if i % 2 == 0 else 2)
        total += d - 9 if d > 9 else d
    return s if total % 10 == 0 else None


DEVICE_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def new_token(nbytes: int = 18) -> str:
    return secrets.token_urlsafe(nbytes)


def client_ip(request: Request, settings: Settings) -> str:
    if settings.trust_proxy:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else ""


def on_campus_network(request: Request, settings: Settings) -> bool:
    """Web-equivalent of a campus Wi-Fi (BSSID) check: the request's source IP
    belongs to the campus network's egress ranges. Browsers cannot read the
    BSSID, so this is what a web app can verify (see docs/design.md)."""
    if not settings.campus_networks:
        return False
    try:
        ip = ipaddress.ip_address(client_ip(request, settings))
    except ValueError:
        return False
    return any(ip in net for net in settings.campus_networks)


# ------------------------------------------------------------------ lesson state

def get_lesson(ctx: Ctx, lesson_id: int) -> dict:
    row = ctx.db.one("SELECT * FROM lessons WHERE id=?", (lesson_id,))
    if not row:
        raise HTTPException(status_code=404, detail="lesson not found")
    return row


def current_lesson(ctx: Ctx) -> dict | None:
    return ctx.db.one("SELECT * FROM lessons WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1")


def attendance_open(lesson: dict, now: float) -> bool:
    return lesson["ended_at"] is None and now < lesson["attendance_closes_at"]


def planned_end(lesson: dict) -> float:
    return lesson["started_at"] + lesson["duration_min"] * 60


def final_qr_active(ctx: Ctx, lesson: dict, now: float) -> bool:
    return lesson["ended_at"] is None and now >= planned_end(lesson) - ctx.settings.final_qr_min * 60


def qr_visible(ctx: Ctx, lesson: dict, now: float) -> bool:
    return lesson["ended_at"] is None and (bool(lesson["qr_open"]) or final_qr_active(ctx, lesson, now))


def checked_in_count(ctx: Ctx, lesson_id: int) -> int:
    return ctx.db.scalar("SELECT COUNT(*) FROM checkins WHERE lesson_id=?", (lesson_id,)) or 0


def current_topic(ctx: Ctx, lesson_id: int) -> dict | None:
    return ctx.db.one(
        "SELECT * FROM topics WHERE lesson_id=? AND started_at IS NOT NULL AND ended_at IS NULL "
        "AND suggested=0 ORDER BY idx DESC LIMIT 1", (lesson_id,))


def lesson_topics(ctx: Ctx, lesson_id: int, include_suggested: bool = False) -> list[dict]:
    sql = "SELECT * FROM topics WHERE lesson_id=?"
    if not include_suggested:
        sql += " AND suggested=0"
    return ctx.db.all(sql + " ORDER BY suggested, idx", (lesson_id,))


def comments_open(ctx: Ctx, lesson: dict) -> bool:
    """Past-class comments stay open even after subsequent lessons start."""
    return True


def loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except ValueError:
        return default


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def pct(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0
