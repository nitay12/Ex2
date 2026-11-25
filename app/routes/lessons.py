"""Lessons: start / next topic / end, the attendance window, QR and band
controls, the broadcast feed and the lecturer's live dashboard."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import totp
from ..context import (Ctx, attendance_open, checked_in_count, current_lesson, final_qr_active,
                       get_lesson, loads, normalize_student_id, planned_end, qr_visible, require_lecturer)
from ..demo import seed_full_classroom_demo
from ..files import parse_roster_upload, read_image_upload
from ..live import latest_poll, match_lesson_roster, poll_rounds, reaction_stats, topic_stats
from ..vision import DetectorError

router = APIRouter(prefix="/api/lecturer")


class StartLesson(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    expected_count: int = Field(default=0, ge=0, le=2000)
    topics: list[str] = Field(default_factory=list)
    duration_min: int | None = Field(default=None, ge=10, le=600)


class Reopen(BaseModel):
    minutes: int = Field(default=5, ge=1, le=120)


class Toggle(BaseModel):
    open: bool


class Band(BaseModel):
    band: str = Field(pattern="^(high|low)$")


def lesson_summary(ctx: Ctx, lesson: dict) -> dict:
    now = ctx.now()
    return {
        "id": lesson["id"],
        "title": lesson["title"],
        "expected_count": lesson["expected_count"],
        "duration_min": lesson["duration_min"],
        "started_at": lesson["started_at"],
        "ended_at": lesson["ended_at"],
        "planned_end": planned_end(lesson),
        "live": lesson["ended_at"] is None,
        "attendance_open": attendance_open(lesson, now),
        "attendance_closes_at": lesson["attendance_closes_at"],
        "band": lesson["band"],
        "band_switched_at": lesson["band_switched_at"],
        "qr_open": bool(lesson["qr_open"]),
        "qr_visible": qr_visible(ctx, lesson, now),
        "final_qr_active": final_qr_active(ctx, lesson, now),
        "report_status": lesson["report_status"],
        "checked_in": checked_in_count(ctx, lesson["id"]),
    }


def _end_lesson(ctx: Ctx, lesson: dict, now: float) -> None:
    with ctx.db.tx() as c:
        c.execute("UPDATE lessons SET ended_at=?, qr_open=0, attendance_closes_at=MIN(attendance_closes_at, ?) "
                  "WHERE id=?", (now, now, lesson["id"]))
        c.execute("UPDATE topics SET ended_at=? WHERE lesson_id=? AND started_at IS NOT NULL "
                  "AND ended_at IS NULL", (now, lesson["id"]))
        c.execute("UPDATE polls SET closed_at=? WHERE lesson_id=? AND closed_at IS NULL",
                  (now, lesson["id"]))


@router.post("/lessons")
def start_lesson(body: StartLesson, ctx: Ctx = Depends(require_lecturer)):
    now = ctx.now()
    running = current_lesson(ctx)
    if running:
        _end_lesson(ctx, running, now)
    s = ctx.settings
    topics = [t.strip() for t in body.topics if t and t.strip()][:30]
    with ctx.db.tx() as c:
        cur = c.execute(
            "INSERT INTO lessons (title, expected_count, duration_min, secret, started_at, "
            "attendance_closes_at) VALUES (?,?,?,?,?,?)",
            (body.title.strip(), body.expected_count, body.duration_min or s.default_duration_min,
             secrets.token_bytes(20), now, now + s.attendance_window_min * 60))
        lesson_id = cur.lastrowid
        if topics:
            for i, name in enumerate(topics):
                c.execute("INSERT INTO topics (lesson_id, idx, name, started_at) VALUES (?,?,?,?)",
                          (lesson_id, i + 1, name[:120], now if i == 0 else None))
        else:
            c.execute("INSERT INTO topics (lesson_id, idx, name, started_at, auto) VALUES (?,?,?,?,1)",
                      (lesson_id, 1, "נושא 1", now))
    return lesson_summary(ctx, get_lesson(ctx, lesson_id))


@router.get("/lessons")
def list_lessons(ctx: Ctx = Depends(require_lecturer)):
    return [lesson_summary(ctx, l) for l in ctx.db.all("SELECT * FROM lessons ORDER BY id DESC")]


@router.post("/lessons/{lesson_id}/next-topic")
def next_topic(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    if lesson["ended_at"] is not None:
        raise HTTPException(409, "lesson ended")
    now = ctx.now()
    with ctx.db.tx() as c:
        c.execute("UPDATE topics SET ended_at=? WHERE lesson_id=? AND started_at IS NOT NULL "
                  "AND ended_at IS NULL", (now, lesson_id))
        planned = c.execute("SELECT id FROM topics WHERE lesson_id=? AND started_at IS NULL "
                            "AND suggested=0 ORDER BY idx LIMIT 1", (lesson_id,)).fetchone()
        if planned:
            c.execute("UPDATE topics SET started_at=? WHERE id=?", (now, planned[0]))
        else:
            idx = c.execute("SELECT COALESCE(MAX(idx),0)+1 FROM topics WHERE lesson_id=? AND suggested=0",
                            (lesson_id,)).fetchone()[0]
            c.execute("INSERT INTO topics (lesson_id, idx, name, started_at, auto) VALUES (?,?,?,?,1)",
                      (lesson_id, idx, f"נושא {idx}", now))
    return {"topics": topic_stats(ctx, lesson_id)}


@router.post("/lessons/{lesson_id}/end")
def end_lesson(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    if lesson["ended_at"] is None:
        _end_lesson(ctx, lesson, ctx.now())
    return lesson_summary(ctx, get_lesson(ctx, lesson_id))


@router.post("/lessons/{lesson_id}/attendance/reopen")
def reopen_attendance(lesson_id: int, body: Reopen, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    if lesson["ended_at"] is not None:
        raise HTTPException(409, "lesson ended")
    ctx.db.execute("UPDATE lessons SET attendance_closes_at=? WHERE id=?",
                   (ctx.now() + body.minutes * 60, lesson_id))
    return lesson_summary(ctx, get_lesson(ctx, lesson_id))


@router.post("/lessons/{lesson_id}/attendance/close")
def close_attendance(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    get_lesson(ctx, lesson_id)
    ctx.db.execute("UPDATE lessons SET attendance_closes_at=MIN(attendance_closes_at, ?) WHERE id=?",
                   (ctx.now(), lesson_id))
    return lesson_summary(ctx, get_lesson(ctx, lesson_id))


@router.post("/lessons/{lesson_id}/qr")
def toggle_qr(lesson_id: int, body: Toggle, ctx: Ctx = Depends(require_lecturer)):
    get_lesson(ctx, lesson_id)
    ctx.db.execute("UPDATE lessons SET qr_open=? WHERE id=?", (1 if body.open else 0, lesson_id))
    return lesson_summary(ctx, get_lesson(ctx, lesson_id))


@router.post("/lessons/{lesson_id}/band")
def set_band(lesson_id: int, body: Band, ctx: Ctx = Depends(require_lecturer)):
    get_lesson(ctx, lesson_id)
    ctx.db.execute("UPDATE lessons SET band=?, band_switched_at=? WHERE id=?",
                   (body.band, ctx.now(), lesson_id))
    return lesson_summary(ctx, get_lesson(ctx, lesson_id))


@router.get("/broadcast")
def broadcast(ctx: Ctx = Depends(require_lecturer)):
    """What the lecturer's laptop should play right now."""
    lesson = current_lesson(ctx)
    now = ctx.now()
    if not lesson or not attendance_open(lesson, now):
        return {"active": False, "band": lesson["band"] if lesson else "high"}
    step = ctx.settings.code_step_s
    return {
        "active": True,
        "lesson_id": lesson["id"],
        "band": lesson["band"],
        "code": totp.totp(lesson["secret"], now, step),
        "next_code": totp.totp(lesson["secret"], now + step, step),
        "rotates_in": totp.seconds_to_rotation(now, step),
    }


def _photo_comparison(checked_in: int, people_count: int, photo_at: float | None,
                      threshold: float = 0.20) -> dict:
    denom = max(checked_in, people_count)
    diff_pct = round(abs(checked_in - people_count) / denom, 4) if denom else 0.0
    discrepancy = denom > 0 and (abs(checked_in - people_count) / denom) > threshold
    msg = (
        f"Discrepancy detected: {checked_in} check-ins vs {people_count} people detected"
        if discrepancy
        else f"Photo verified: {people_count} people detected vs {checked_in} check-ins"
    )
    return {
        "people_count": people_count,
        "checked_in": checked_in,
        "diff_pct": diff_pct,
        "discrepancy": discrepancy,
        "at": photo_at,
        "message": msg,
    }


def attendance_block(ctx: Ctx, lesson: dict) -> dict:
    rows = ctx.db.all("SELECT * FROM checkins WHERE lesson_id=? ORDER BY at", (lesson["id"],))
    flagged = [r for r in rows if loads(r["flags"], [])]
    count = len(rows)
    expected = lesson["expected_count"]
    photo_check = None
    if lesson.get("photo_count") is not None:
        photo_check = _photo_comparison(
            count,
            lesson["photo_count"],
            lesson.get("photo_at"),
            ctx.settings.photo_discrepancy_ratio,
        )
    roster = ctx.db.all("SELECT student_id, name FROM lesson_roster WHERE lesson_id=? ORDER BY id", (lesson["id"],))
    roster_info = match_lesson_roster(roster, rows) if roster else None
    return {
        "count": count,
        "expected": expected,
        "missing": max(expected - count, 0) if expected else None,
        "by_sound": sum(1 for r in rows if r["method"] == "sound"),
        "by_qr": sum(1 for r in rows if r["method"] == "qr"),
        "flagged": len(flagged),
        "late": sum(1 for r in rows if r["late"]),
        "wifi_confirmed": sum(1 for r in rows if r["wifi"]),
        "flags": [{"student_id": r["student_id"], "name": r["name"], "at": r["at"],
                   "method": r["method"], "reasons": loads(r["flags"], [])} for r in flagged],
        "photo_check": photo_check,
        "roster_total": roster_info["total"] if roster_info else 0,
        "roster_present": len(roster_info["present"]) if roster_info else 0,
        "roster_missing": roster_info["missing"] if roster_info else [],
    }


@router.get("/live")
def live_dashboard(ctx: Ctx = Depends(require_lecturer)):
    """Everything the dashboard needs, polled every 1-2 seconds."""
    lesson = current_lesson(ctx)
    now = ctx.now()
    if not lesson:
        return {"lesson": None, "now": now}
    poll = latest_poll(ctx, lesson["id"])
    topics = topic_stats(ctx, lesson["id"])
    return {
        "now": now,
        "lesson": lesson_summary(ctx, lesson),
        "attendance": attendance_block(ctx, lesson),
        "reactions": reaction_stats(ctx, lesson["id"], now),
        "topics": topics,
        "alerts": [{"topic_id": t["id"], "topic": t["name"], "pct": t["confused_pct"]}
                   for t in topics if t["alert"]],
        "poll": {"rounds": poll_rounds(ctx, poll), "current_id": poll["id"]} if poll else None,
        "open_questions": ctx.db.scalar(
            "SELECT COUNT(*) FROM questions WHERE lesson_id=? AND answered_in_class=0",
            (lesson["id"],)) or 0,
    }


@router.post("/lessons/{lesson_id}/attendance/photo-count")
def count_attendance_from_photo(
    lesson_id: int,
    file: UploadFile = File(...),
    ctx: Ctx = Depends(require_lecturer),
):
    """Count generic 'person' bounding boxes in a classroom photo via YOLO and compare vs check-ins."""
    get_lesson(ctx, lesson_id)
    data, _ext, _mime = read_image_upload(file, ctx.settings.max_pdf_mb)
    if ctx.detector is None:
        raise HTTPException(503, "person detector not configured")
    try:
        result = ctx.detector.count_people(data)
    except DetectorError as exc:
        raise HTTPException(422, str(exc)) from exc
    people_count = int(result["count"])
    now = ctx.now()
    ctx.db.execute("UPDATE lessons SET photo_count=?, photo_at=? WHERE id=?", (people_count, now, lesson_id))
    checked_in = checked_in_count(ctx, lesson_id)
    out = _photo_comparison(checked_in, people_count, now, ctx.settings.photo_discrepancy_ratio)
    out["confidence_avg"] = result.get("confidence_avg")
    out["model"] = result.get("model")
    out["annotated_image"] = result.get("annotated_image")
    return out


@router.post("/lessons/{lesson_id}/roster")
def upload_lesson_roster(
    lesson_id: int,
    file: UploadFile = File(...),
    ctx: Ctx = Depends(require_lecturer),
):
    """Import a CSV or XLSX student roster to update expected count and track missing students."""
    get_lesson(ctx, lesson_id)
    entries = parse_roster_upload(file, normalize_student_id, ctx.settings.max_pdf_mb)
    now = ctx.now()
    with ctx.db.tx() as c:
        c.execute("DELETE FROM lesson_roster WHERE lesson_id=?", (lesson_id,))
        for item in entries:
            c.execute(
                "INSERT INTO lesson_roster (lesson_id, student_id, name, added_at) VALUES (?,?,?,?)",
                (lesson_id, item["student_id"], item["name"], now),
            )
        c.execute("UPDATE lessons SET expected_count=? WHERE id=?", (len(entries), lesson_id))
    updated = get_lesson(ctx, lesson_id)
    return {
        "lesson_id": lesson_id,
        "count": len(entries),
        "expected_count": updated["expected_count"],
        "students": entries,
        "attendance": attendance_block(ctx, updated),
    }


@router.delete("/lessons/{lesson_id}/roster")
def clear_lesson_roster(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    """Remove the imported roster for a lesson."""
    get_lesson(ctx, lesson_id)
    ctx.db.execute("DELETE FROM lesson_roster WHERE lesson_id=?", (lesson_id,))
    return {"cleared": True, "lesson_id": lesson_id}


@router.post("/demo-seed")
def load_demo_classroom_data(ctx: Ctx = Depends(require_lecturer)):
    """Populate rich sample classroom data (live lesson, completed lesson report, and graded homework)."""
    return seed_full_classroom_demo(ctx)
