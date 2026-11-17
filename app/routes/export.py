"""Attendance table and export (CSV per lesson, XLSX with one sheet per lesson)."""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from ..context import Ctx, get_lesson, loads, require_lecturer
from ..live import match_lesson_roster

router = APIRouter(prefix="/api/lecturer")

COLUMNS = ["Student ID", "Name", "Check-in time", "Method", "Late", "Flags", "Signal dB"]
FLAG_LABELS = {"late_code": "late code (possible relay)", "shared_device": "shared device"}


def attendance_rows(ctx: Ctx, lesson_id: int, include_absent: bool = False) -> list[dict]:
    tz = ZoneInfo(ctx.settings.timezone)
    rows = ctx.db.all("SELECT * FROM checkins WHERE lesson_id=? ORDER BY at", (lesson_id,))
    out = [{
        "Student ID": r["student_id"],
        "Name": r["name"],
        "Check-in time": datetime.fromtimestamp(r["at"], tz).strftime("%Y-%m-%d %H:%M:%S"),
        "Method": "QR" if r["method"] == "qr" else "sound",
        "Late": "yes" if r["late"] else "no",
        "Flags": "; ".join(FLAG_LABELS.get(f, f) for f in loads(r["flags"], [])),
        "Signal dB": r["signal_db"] if r["signal_db"] is not None else "",
        # extra fields for the in-app table only (not exported)
        "_at": r["at"], "_wifi": bool(r["wifi"]),
    } for r in rows]
    if include_absent:
        roster = ctx.db.all("SELECT student_id, name FROM lesson_roster WHERE lesson_id=? ORDER BY id", (lesson_id,))
        if roster:
            matched = match_lesson_roster(roster, rows)
            for m in matched["missing"]:
                out.append({
                    "Student ID": m["student_id"],
                    "Name": m["name"],
                    "Check-in time": "",
                    "Method": "absent",
                    "Late": "no",
                    "Flags": "absent (not checked in)",
                    "Signal dB": "",
                    "_at": None, "_wifi": False,
                })
    return out


@router.get("/lessons/{lesson_id}/attendance")
def attendance_table(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    checkins = ctx.db.all("SELECT * FROM checkins WHERE lesson_id=? ORDER BY at", (lesson_id,))
    roster = ctx.db.all("SELECT student_id, name FROM lesson_roster WHERE lesson_id=? ORDER BY id", (lesson_id,))
    roster_info = match_lesson_roster(roster, checkins) if roster else None
    return {
        "lesson": {"id": lesson["id"], "title": lesson["title"], "started_at": lesson["started_at"],
                   "expected_count": lesson["expected_count"]},
        "columns": COLUMNS,
        "rows": attendance_rows(ctx, lesson_id),
        "roster_total": roster_info["total"] if roster_info else 0,
        "roster_present": len(roster_info["present"]) if roster_info else 0,
        "roster_missing": roster_info["missing"] if roster_info else [],
    }


def _filename(lesson: dict) -> str:
    return f"attendance_lesson_{lesson['id']}"


@router.get("/lessons/{lesson_id}/attendance.csv")
def attendance_csv(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for r in attendance_rows(ctx, lesson_id, include_absent=True):
        w.writerow([r[c] for c in COLUMNS])
    data = "\ufeff" + buf.getvalue()  # BOM so Excel opens Hebrew correctly
    return Response(data.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{_filename(lesson)}.csv"'})


def _sheet_title(lesson: dict, tz: ZoneInfo, used: set) -> str:
    date = datetime.fromtimestamp(lesson["started_at"], tz).strftime("%Y-%m-%d")
    base = re.sub(r"[\[\]:*?/\\]", " ", f"{date} {lesson['title']}").strip()[:31] or f"Lesson {lesson['id']}"
    title, n = base, 2
    while title.lower() in used:
        suffix = f" ({n})"
        title = base[:31 - len(suffix)] + suffix
        n += 1
    used.add(title.lower())
    return title


@router.get("/attendance.xlsx")
def attendance_xlsx(ctx: Ctx = Depends(require_lecturer)):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    tz = ZoneInfo(ctx.settings.timezone)
    wb = Workbook()
    wb.remove(wb.active)
    used: set = set()
    lessons = ctx.db.all("SELECT * FROM lessons ORDER BY started_at")
    for lesson in lessons:
        ws = wb.create_sheet(_sheet_title(lesson, tz, used))
        ws.sheet_view.rightToLeft = True
        ws.append(COLUMNS)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for r in attendance_rows(ctx, lesson["id"], include_absent=True):
            ws.append([r[c] for c in COLUMNS])
        for col, width in zip("ABCDEFG", (12, 24, 20, 8, 6, 30, 10)):
            ws.column_dimensions[col].width = width
    if not lessons:
        wb.create_sheet("No lessons").append(COLUMNS)
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="attendance.xlsx"'})
