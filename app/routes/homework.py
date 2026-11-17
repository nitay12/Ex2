"""Homework: exercises, PDF & image submissions with pytesseract OCR,
explicit peer comparison against class average/best, scores/ranks, lecturer edit/hide,
and release (amending ADR-0005)."""
from __future__ import annotations

import random
import re

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..adapters.llm import AdapterError
from ..context import Ctx, dumps, get_ctx, loads, new_token, normalize_student_id, require_lecturer
from ..files import extract_assignment_text, read_assignment_upload

router = APIRouter(prefix="/api")

STATUSES = ("met", "partial", "missing")
REDACTED = "[הוסר]"


class ReviewEdit(BaseModel):
    review: dict | None = None
    hidden: bool | None = None


class Release(BaseModel):
    released: bool = True


def _exercise(ctx: Ctx, exercise_id: int) -> dict:
    ex = ctx.db.one("SELECT * FROM exercises WHERE id=?", (exercise_id,))
    if not ex:
        raise HTTPException(404, "exercise not found")
    return ex


def _public_exercise(ctx: Ctx, ex: dict) -> dict:
    return {"id": ex["id"], "title": ex["title"], "requirements": ex["requirements"],
            "criteria": loads(ex["criteria_json"], []), "deadline": ex["deadline"],
            "open": ctx.now() < ex["deadline"], "released": bool(ex["released"])}


def anonymize(text: str, student_id: str, name: str) -> str:
    """Remove the submitter's ID and name (and any other ID-like numbers or emails)."""
    out = text or ""
    ids = {student_id, student_id.lstrip("0")} - {""}
    for value in sorted(ids, key=len, reverse=True):
        out = out.replace(value, REDACTED)
    out = re.sub(r"\b\d{7,9}\b", REDACTED, out)
    out = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", REDACTED, out)
    parts = [name] + [p for p in name.split() if len(p) >= 2]
    for p in sorted(set(parts), key=len, reverse=True):
        out = re.sub(re.escape(p), REDACTED, out, flags=re.IGNORECASE)
    return out


# ---------------------------------------------------------------- lecturer

@router.post("/lecturer/exercises")
def create_exercise(title: str = Form(..., min_length=1, max_length=200),
                    requirements: str = Form(""), criteria: str = Form(""),
                    deadline: float = Form(...), solution_text: str = Form(""),
                    solution_file: UploadFile | None = File(None),
                    ctx: Ctx = Depends(require_lecturer)):
    crit = [c.strip(" -•\t") for c in criteria.splitlines() if c.strip(" -•\t")]
    if not crit:
        raise HTTPException(422, "at least one review criterion is required")
    solution = solution_text.strip()
    data = None
    ext = ".pdf"
    if solution_file is not None and solution_file.filename:
        data, ext, mime = read_assignment_upload(solution_file, ctx.settings.max_pdf_mb)
        extracted = extract_assignment_text(data, mime, ocr_fn=ctx.ocr)
        solution = (solution + "\n\n" + extracted).strip()
    cur = ctx.db.execute(
        "INSERT INTO exercises (title, requirements, criteria_json, deadline, solution_text, created_at) "
        "VALUES (?,?,?,?,?,?)", (title.strip(), requirements.strip(), dumps(crit), deadline, solution, ctx.now()))
    ex_id = cur.lastrowid
    if data is not None:
        dest = ctx.settings.upload_dir / f"exercise_{ex_id}" / f"solution{ext}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        ctx.db.execute("UPDATE exercises SET solution_path=? WHERE id=?", (str(dest), ex_id))
    return lecturer_exercise(ex_id, ctx)


@router.get("/lecturer/exercises")
def lecturer_exercises(ctx: Ctx = Depends(require_lecturer)):
    out = []
    for ex in ctx.db.all("SELECT * FROM exercises ORDER BY id DESC"):
        item = _public_exercise(ctx, ex)
        item.update(review_status=ex["review_status"],
                    submissions=ctx.db.scalar("SELECT COUNT(*) FROM submissions WHERE exercise_id=?",
                                              (ex["id"],)) or 0)
        out.append(item)
    return out


@router.get("/lecturer/exercises/{exercise_id}")
def lecturer_exercise(exercise_id: int, ctx: Ctx = Depends(require_lecturer)):
    ex = _exercise(ctx, exercise_id)
    subs = ctx.db.all("SELECT * FROM submissions WHERE exercise_id=? ORDER BY student_id", (exercise_id,))
    item = _public_exercise(ctx, ex)
    item.update(
        solution_text=ex["solution_text"], review_status=ex["review_status"], review_error=ex["review_error"],
        peer_stats=loads(ex["peer_stats_json"], None),
        submission_count=len(subs),
        submissions=[{"id": s["id"], "student_id": s["student_id"], "name": s["name"],
                      "uploaded_at": s["uploaded_at"], "mime_type": s["mime_type"],
                      "has_text": bool(s["text"].strip()),
                      "review": loads(s["review_json"], None), "hidden": bool(s["hidden"]),
                      "edited": bool(s["edited"])} for s in subs])
    return item


@router.post("/lecturer/exercises/{exercise_id}/review")
def start_review(exercise_id: int, background: BackgroundTasks, ctx: Ctx = Depends(require_lecturer)):
    ex = _exercise(ctx, exercise_id)
    if ctx.now() < ex["deadline"]:
        raise HTTPException(409, "the deadline has not passed yet")
    if ex["review_status"] in ("running", "done"):
        raise HTTPException(409, f"review already {ex['review_status']}")
    ctx.db.execute("UPDATE exercises SET review_status='running', review_error=NULL WHERE id=?", (exercise_id,))
    background.add_task(run_review, ctx, exercise_id)
    return {"review_status": "running"}


def _derive_score(items: list[dict], raw_score) -> float:
    if raw_score is not None:
        try:
            return round(max(0.0, min(100.0, float(raw_score))), 1)
        except (TypeError, ValueError):
            pass
    if not items:
        return 0.0
    pts = {"met": 100.0, "partial": 50.0, "missing": 0.0}
    return round(sum(pts.get(it["status"], 50.0) for it in items) / len(items), 1)


def _normalize_table(raw_table) -> list[dict]:
    if not isinstance(raw_table, list):
        return []
    rows = []
    for row in raw_table:
        if not isinstance(row, dict):
            continue
        rows.append({
            "aspect": str(row.get("aspect") or "").strip(),
            "student_solution": str(row.get("student_solution") or "").strip(),
            "class_average": str(row.get("class_average") or "").strip(),
            "best_solution": str(row.get("best_solution") or "").strip(),
        })
    return rows


def _normalize_review(raw: dict, criteria: list[str]) -> dict:
    by_name = {str(c.get("criterion", "")).strip(): c for c in raw.get("criteria", []) if isinstance(c, dict)}
    items = []
    for i, name in enumerate(criteria):
        c = by_name.get(name)
        if c is None and i < len(raw.get("criteria", [])):
            c = raw["criteria"][i]
        c = c if isinstance(c, dict) else {}
        status = c.get("status") if c.get("status") in STATUSES else "partial"
        items.append({"criterion": name, "status": status, "comment": str(c.get("comment") or ""),
                      "suggestion": str(c.get("suggestion") or "")})
    out = {
        "score": _derive_score(items, raw.get("score")),
        "summary": str(raw.get("summary") or ""),
        "peer_comparison_paragraph": str(raw.get("peer_comparison_paragraph") or "").strip(),
        "comparison_table": _normalize_table(raw.get("comparison_table")),
        "criteria": items,
    }
    for extra in ("rank", "percentile", "class_average", "highest_score", "total_reviewed"):
        if extra in raw and raw[extra] is not None:
            out[extra] = raw[extra]
    return out


def _attach_peer_stats(ctx: Ctx, reviewed: list[tuple[int, dict]]) -> dict | None:
    if not reviewed:
        return None
    scores = [float(r["score"]) for _, r in reviewed]
    avg = round(sum(scores) / len(scores), 1)
    best = round(max(scores), 1)
    worst = round(min(scores), 1)
    total = len(scores)
    stats = {
        "class_average": avg,
        "highest_score": best,
        "lowest_score": worst,
        "total_reviewed": total,
    }
    for sid, rev in reviewed:
        s = float(rev["score"])
        rank = 1 + sum(1 for other in scores if other > s)
        pct = round(100.0 * sum(1 for other in scores if other <= s) / total, 1)
        rev["rank"] = rank
        rev["percentile"] = pct
        rev["class_average"] = avg
        rev["highest_score"] = best
        rev["total_reviewed"] = total
        if not rev["peer_comparison_paragraph"]:
            rev["peer_comparison_paragraph"] = (
                f"ציון ההגשה שלך הוא {s}, בדירוג {rank} מתוך {total} "
                f"(ממוצע כיתתי: {avg}, הציון הגבוה בכיתה: {best})."
            )
        ctx.db.execute("UPDATE submissions SET review_json=? WHERE id=?", (dumps(rev), sid))
    return stats


def run_review(ctx: Ctx, exercise_id: int, rng: random.Random | None = None) -> None:
    rng = rng or random.Random()
    ex = _exercise(ctx, exercise_id)
    criteria = loads(ex["criteria_json"], [])
    subs = ctx.db.all("SELECT * FROM submissions WHERE exercise_id=? ORDER BY id", (exercise_id,))
    anon = {s["id"]: anonymize(s["text"], s["student_id"], s["name"]) for s in subs}
    failures = 0
    reviewed: list[tuple[int, dict]] = []
    for s in subs:
        if not anon[s["id"]].strip():
            review = {
                "summary": "לא ניתן היה לחלץ טקסט מההגשה (גם לאחר OCR).",
                "criteria": [],
                "error": "no_text",
            }
            ctx.db.execute("UPDATE submissions SET review_json=?, edited=0 WHERE id=?", (dumps(review), s["id"]))
        else:
            others = [anon[o["id"]] for o in subs if o["id"] != s["id"] and anon[o["id"]].strip()]
            peers = rng.sample(others, min(5, len(others)))
            try:
                review = _normalize_review(
                    ctx.llm.review_submission(ex["requirements"], criteria, ex["solution_text"],
                                              anon[s["id"]], peers), criteria)
                reviewed.append((s["id"], review))
                ctx.db.execute("UPDATE submissions SET review_json=?, edited=0 WHERE id=?", (dumps(review), s["id"]))
            except (AdapterError, AttributeError, TypeError) as exc:
                failures += 1
                review = {"summary": "", "criteria": [], "error": f"llm: {exc}"}
                ctx.db.execute("UPDATE submissions SET review_json=?, edited=0 WHERE id=?", (dumps(review), s["id"]))

    peer_stats = _attach_peer_stats(ctx, reviewed)
    status = "failed" if subs and failures == len(subs) else "done"
    ctx.db.execute(
        "UPDATE exercises SET review_status=?, review_error=?, patterns_json=NULL, peer_stats_json=? WHERE id=?",
        (status, f"{failures} reviews failed" if failures else None,
         dumps(peer_stats) if peer_stats else None, exercise_id),
    )


@router.put("/lecturer/submissions/{submission_id}/review")
def edit_review(submission_id: int, body: ReviewEdit, ctx: Ctx = Depends(require_lecturer)):
    s = ctx.db.one("SELECT * FROM submissions WHERE id=?", (submission_id,))
    if not s:
        raise HTTPException(404, "submission not found")
    if body.review is not None:
        ex = _exercise(ctx, s["exercise_id"])
        existing = loads(s["review_json"], {}) or {}
        merged = {**existing, **body.review}
        review = _normalize_review(merged, loads(ex["criteria_json"], []))
        ctx.db.execute("UPDATE submissions SET review_json=?, edited=1 WHERE id=?", (dumps(review), submission_id))
    if body.hidden is not None:
        ctx.db.execute("UPDATE submissions SET hidden=? WHERE id=?", (int(body.hidden), submission_id))
    s = ctx.db.one("SELECT id, review_json, hidden, edited FROM submissions WHERE id=?", (submission_id,))
    return {"id": s["id"], "review": loads(s["review_json"], None), "hidden": bool(s["hidden"]),
            "edited": bool(s["edited"])}


@router.post("/lecturer/exercises/{exercise_id}/release")
def release(exercise_id: int, body: Release, ctx: Ctx = Depends(require_lecturer)):
    ex = _exercise(ctx, exercise_id)
    if body.released and ex["review_status"] != "done":
        raise HTTPException(409, "run the review first")
    ctx.db.execute("UPDATE exercises SET released=?, released_at=? WHERE id=?",
                   (int(body.released), ctx.now() if body.released else None, exercise_id))
    return {"released": body.released}


@router.get("/lecturer/submissions/{submission_id}/file")
def submission_file(submission_id: int, ctx: Ctx = Depends(require_lecturer)):
    s = ctx.db.one("SELECT file_path, mime_type FROM submissions WHERE id=?", (submission_id,))
    if not s:
        raise HTTPException(404, "submission not found")
    return FileResponse(s["file_path"], media_type=s["mime_type"] or "application/pdf")


# ----------------------------------------------------------------- student

@router.get("/exercises")
def student_exercises(ctx: Ctx = Depends(get_ctx)):
    return [_public_exercise(ctx, ex) for ex in ctx.db.all("SELECT * FROM exercises ORDER BY deadline DESC")]


@router.post("/exercises/{exercise_id}/submission")
def submit(exercise_id: int, student_id: str = Form(...), name: str = Form(...),
           receipt: str = Form(""), file: UploadFile = File(...), ctx: Ctx = Depends(get_ctx)):
    ex = _exercise(ctx, exercise_id)
    now = ctx.now()
    if now >= ex["deadline"]:
        raise HTTPException(409, "the deadline has passed")
    sid = normalize_student_id(student_id)
    if not sid:
        raise HTTPException(422, "invalid student id")
    name = " ".join(name.split())
    if not (2 <= len(name) <= 60):
        raise HTTPException(422, "invalid name")
    data, ext, mime = read_assignment_upload(file, ctx.settings.max_pdf_mb)
    existing = ctx.db.one("SELECT * FROM submissions WHERE exercise_id=? AND student_id=?", (exercise_id, sid))
    if existing and receipt != existing["receipt"]:
        raise HTTPException(403, "this ID already submitted from another device")
    dest = ctx.settings.upload_dir / f"exercise_{exercise_id}" / f"{sid}{ext}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    text = extract_assignment_text(data, mime, ocr_fn=ctx.ocr)
    if existing:
        ctx.db.execute("UPDATE submissions SET name=?, file_path=?, mime_type=?, text=?, uploaded_at=? WHERE id=?",
                       (name, str(dest), mime, text, now, existing["id"]))
        return {"receipt": existing["receipt"], "uploaded_at": now, "replaced": True, "text_chars": len(text)}
    rec = new_token()
    ctx.db.execute(
        "INSERT INTO submissions (exercise_id, student_id, name, receipt, file_path, mime_type, text, uploaded_at) "
        "VALUES (?,?,?,?,?,?,?,?)", (exercise_id, sid, name, rec, str(dest), mime, text, now))
    return {"receipt": rec, "uploaded_at": now, "replaced": False, "text_chars": len(text)}


@router.get("/exercises/{exercise_id}/mine")
def my_submission(exercise_id: int, receipt: str = Query(..., max_length=64), ctx: Ctx = Depends(get_ctx)):
    ex = _exercise(ctx, exercise_id)
    s = ctx.db.one("SELECT * FROM submissions WHERE exercise_id=? AND receipt=?", (exercise_id, receipt))
    if not s:
        raise HTTPException(404, "no submission for this receipt")
    out = {"submitted": True, "uploaded_at": s["uploaded_at"], "released": bool(ex["released"]),
           "review": None, "peer_stats": None}
    if ex["released"]:
        review = loads(s["review_json"], None)
        if review and not s["hidden"] and not review.get("error"):
            out["review"] = review
        out["peer_stats"] = loads(ex["peer_stats_json"], None)
    return out
