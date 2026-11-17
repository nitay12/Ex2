"""Attendance: check-in by sound or QR ticket, flags, failure reports, the
automatic band switch and the student's live view."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from .. import totp
from ..context import (DEVICE_RE, Ctx, attendance_open, current_lesson, dumps, get_ctx, loads,
                       new_token, normalize_student_id, on_campus_network, qr_visible)
from ..live import open_poll, poll_rounds, revealed_poll, topic_stats

router = APIRouter(prefix="/api")


class CheckIn(BaseModel):
    student_id: str = Field(max_length=20)
    name: str = Field(max_length=80)
    device_id: str = Field(max_length=64)
    method: str = Field(pattern="^(sound|qr)$")
    code: str | None = Field(default=None, max_length=10)
    qr_ticket: str | None = Field(default=None, max_length=64)
    signal_db: float | None = None


class Failure(BaseModel):
    device_id: str = Field(max_length=64)
    reason: str = Field(default="timeout", max_length=30)


class Redeem(BaseModel):
    code: str = Field(max_length=32)


def maybe_switch_band(ctx: Ctx, lesson_id: int) -> str:
    """Move to the lower, more reliable band when >40% of sound check-in
    attempts in the high band end in an error or a flag."""
    lesson = ctx.db.one("SELECT band FROM lessons WHERE id=?", (lesson_id,))
    if lesson["band"] != "high":
        return lesson["band"]
    q = "SELECT {} FROM checkin_events WHERE lesson_id=? AND band='high' AND kind{}"
    failing_devices = ctx.db.scalar(q.format("COUNT(DISTINCT device_id)", " IN ('failed','invalid')"),
                                    (lesson_id,)) or 0
    flagged = ctx.db.scalar(q.format("COUNT(*)", "='flagged'"), (lesson_id,)) or 0
    ok = ctx.db.scalar(q.format("COUNT(*)", "='ok'"), (lesson_id,)) or 0
    errors = failing_devices + flagged
    total = errors + ok
    s = ctx.settings
    if total >= s.band_switch_min_events and errors / total > s.band_switch_ratio:
        ctx.db.execute("UPDATE lessons SET band='low', band_switched_at=? WHERE id=? AND band='high'",
                       (ctx.now(), lesson_id))
        return "low"
    return "high"


def _event(ctx: Ctx, lesson: dict, kind: str, device_id: str) -> None:
    ctx.db.execute("INSERT INTO checkin_events (lesson_id, band, kind, device_id, at) VALUES (?,?,?,?,?)",
                   (lesson["id"], lesson["band"], kind, device_id, ctx.now()))


@router.post("/checkin")
def check_in(body: CheckIn, request: Request, ctx: Ctx = Depends(get_ctx)):
    student_id = normalize_student_id(body.student_id)
    if not student_id:
        raise HTTPException(422, "invalid student id")
    name = " ".join(body.name.split())
    if not (2 <= len(name) <= 60):
        raise HTTPException(422, "invalid name")
    if not DEVICE_RE.match(body.device_id):
        raise HTTPException(422, "invalid device id")

    lesson = current_lesson(ctx)
    if not lesson:
        return {"status": "no_lesson"}
    now = ctx.now()
    s = ctx.settings
    wifi = on_campus_network(request, s)
    flags: list[str] = []
    ticket_row = None

    if body.method == "sound":
        if not attendance_open(lesson, now):
            return {"status": "closed", "lesson": {"id": lesson["id"], "title": lesson["title"]}}
        check = totp.verify(lesson["secret"], body.code or "", now, s.code_step_s, s.grace_s)
        if not check.valid:
            _event(ctx, lesson, "invalid", body.device_id)
            maybe_switch_band(ctx, lesson["id"])
            return {"status": "invalid_code"}
        if check.late and not wifi:
            flags.append("late_code")
    else:
        ticket_row = ctx.db.one("SELECT * FROM qr_tickets WHERE ticket=?", (body.qr_ticket or "",))
        if (not ticket_row or ticket_row["lesson_id"] != lesson["id"] or ticket_row["used"]
                or ticket_row["expires_at"] < now):
            return {"status": "qr_expired"}

    existing = ctx.db.one("SELECT at, method FROM checkins WHERE lesson_id=? AND student_id=?",
                          (lesson["id"], student_id))
    if existing:
        return {"status": "already", "at": existing["at"],
                "lesson": {"id": lesson["id"], "title": lesson["title"]}}

    late = now > lesson["started_at"] + s.late_after_min * 60
    token = new_token()
    with ctx.db.tx() as c:
        others = c.execute("SELECT id, flags FROM checkins WHERE lesson_id=? AND device_id=? "
                           "AND student_id != ?", (lesson["id"], body.device_id, student_id)).fetchall()
        if others:
            flags.append("shared_device")
            for o in others:
                of = loads(o["flags"], [])
                if "shared_device" not in of:
                    of.append("shared_device")
                    c.execute("UPDATE checkins SET flags=? WHERE id=?", (dumps(of), o["id"]))
        signal = None if body.signal_db is None else max(-200.0, min(200.0, round(body.signal_db, 1)))
        c.execute(
            "INSERT INTO checkins (lesson_id, student_id, name, device_id, at, method, late, flags, "
            "signal_db, band, wifi) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (lesson["id"], student_id, name, body.device_id, now, body.method, int(late), dumps(flags),
             signal if body.method == "sound" else None, lesson["band"], int(wifi)))
        c.execute("INSERT INTO lesson_tokens (token, lesson_id) VALUES (?,?)", (token, lesson["id"]))
        if ticket_row:
            c.execute("UPDATE qr_tickets SET used=1 WHERE ticket=?", (ticket_row["ticket"],))
    if body.method == "sound":
        _event(ctx, lesson, "flagged" if flags else "ok", body.device_id)
        maybe_switch_band(ctx, lesson["id"])
    return {"status": "ok", "token": token, "late": late, "method": body.method, "at": now,
            "lesson": {"id": lesson["id"], "title": lesson["title"]}}


@router.post("/checkin/failure")
def check_in_failure(body: Failure, ctx: Ctx = Depends(get_ctx)):
    """The phone gave up listening ("Couldn't hear"). Counts toward the band switch."""
    lesson = current_lesson(ctx)
    if not lesson or not attendance_open(lesson, ctx.now()) or not DEVICE_RE.match(body.device_id):
        return {"recorded": False}
    if body.reason == "timeout":
        _event(ctx, lesson, "failed", body.device_id)
    band = maybe_switch_band(ctx, lesson["id"])
    return {"recorded": True, "band": band}


@router.post("/qr/redeem")
def redeem_qr(body: Redeem, ctx: Ctx = Depends(get_ctx)):
    """Exchange a short-lived QR code (seconds) for a check-in ticket (minutes),
    so a first-time student has time to type their ID."""
    lesson = current_lesson(ctx)
    now = ctx.now()
    if not lesson or not qr_visible(ctx, lesson, now):
        return {"status": "expired"}
    s = ctx.settings
    counter = int(now // s.qr_step_s)
    valid = {totp.short_code(lesson["secret"], "qr", counter - i) for i in range(s.qr_accept_windows)}
    if body.code not in valid:
        return {"status": "expired"}
    ticket = new_token()
    ctx.db.execute("INSERT INTO qr_tickets (ticket, lesson_id, expires_at) VALUES (?,?,?)",
                   (ticket, lesson["id"], now + s.qr_ticket_ttl_s))
    return {"status": "ok", "ticket": ticket, "expires_in": s.qr_ticket_ttl_s,
            "lesson": {"id": lesson["id"], "title": lesson["title"]}}


@router.get("/student/live")
def student_live(ctx: Ctx = Depends(get_ctx), x_lesson_token: str | None = Header(default=None)):
    """Student page state, polled every 1-2 seconds. Never contains the class code."""
    lesson = current_lesson(ctx)
    now = ctx.now()
    if not lesson:
        return {"lesson": None, "now": now}
    token = (x_lesson_token or "").strip()
    has_token = bool(token) and bool(ctx.db.scalar(
        "SELECT 1 FROM lesson_tokens WHERE token=? AND lesson_id=?", (token, lesson["id"])))
    out = {
        "now": now,
        "lesson": {"id": lesson["id"], "title": lesson["title"], "band": lesson["band"],
                   "attendance_open": attendance_open(lesson, now),
                   "qr_visible": qr_visible(ctx, lesson, now)},
        "checked_in": has_token,
    }
    if has_token:
        poll = open_poll(ctx, lesson["id"])
        if poll:
            mine = ctx.db.one("SELECT choice, confidence FROM poll_answers WHERE poll_id=? AND token=?",
                              (poll["id"], token))
            out["poll"] = {"id": poll["id"], "question": poll["question"],
                           "options": loads(poll["options_json"], {}), "round": poll["round"],
                           "my_choice": mine["choice"] if mine else None,
                           "my_confidence": mine["confidence"] if mine else None}
        else:
            out["poll"] = None
        rp = revealed_poll(ctx, lesson["id"])
        out["revealed"] = {"rounds": poll_rounds(ctx, rp, revealed_only=True)} if rp else None
        out["topics"] = [t for t in topic_stats(ctx, lesson["id"], token) if t["started"]]
        for t in out["topics"]:  # students never see others' confusion numbers
            for k in ("confused_count", "confused_pct", "alert", "alert_at"):
                t.pop(k, None)
    return out
