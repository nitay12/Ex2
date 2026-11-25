"""Lesson report: recording/slides upload, background transcription and LLM
work, AI presentation summary, runtime AI config, the reaction timeline,
draft answers, focused topic summaries, and the student-facing lesson pages."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..adapters.llm import AdapterError, NullLLM, OpenAICompatibleLLM
from ..adapters.transcription import NullTranscriber, OpenAICompatibleTranscriber
from ..config import read_ai_config, write_ai_config
from ..context import (Ctx, checked_in_count, comments_open, dumps, get_ctx, get_lesson,
                       lesson_topics, loads, pct, require_lecturer)
from ..files import read_slides_upload, safe_ext, save_upload
from ..live import REACTIONS, poll_rounds

router = APIRouter(prefix="/api")

PEAK_MIN = 0.15
MAX_PEAKS = 5


class DraftAction(BaseModel):
    action: str = Field(pattern="^(approve|reject|next_lesson|reopen)$")
    answer: str | None = Field(default=None, max_length=5000)


class TopicSummary(BaseModel):
    published: bool
    summary: str | None = Field(default=None, max_length=10000)


class AIConfigBody(BaseModel):
    llm_api_key: str | None = Field(default=None, max_length=500)
    llm_base_url: str | None = Field(default=None, max_length=500)
    llm_model: str | None = Field(default=None, max_length=200)
    stt_api_key: str | None = Field(default=None, max_length=500)
    stt_base_url: str | None = Field(default=None, max_length=500)
    stt_model: str | None = Field(default=None, max_length=200)


# ----------------------------------------------------------- runtime AI config

def _mask_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    return f"••••{key[-4:]}" if len(key) >= 4 else "••••"


def _ai_config_status(ctx: Ctx) -> dict:
    cfg = read_ai_config(ctx.settings)
    llm_ok = not isinstance(ctx.llm, NullLLM)
    stt_ok = not isinstance(ctx.transcriber, NullTranscriber)
    llm_key = getattr(ctx.llm, "api_key", "") or cfg.get("llm_api_key", "") or os.environ.get("NOCHACH_LLM_API_KEY", "")
    stt_key = getattr(ctx.transcriber, "api_key", "") or cfg.get("stt_api_key", "") or os.environ.get("NOCHACH_STT_API_KEY", "")
    return {
        "llm_configured": llm_ok,
        "llm_key_hint": _mask_key(llm_key),
        "llm_base_url": getattr(ctx.llm, "base_url", None) or cfg.get("llm_base_url") or os.environ.get(
            "NOCHACH_LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"),
        "llm_model": getattr(ctx.llm, "model", None) or cfg.get("llm_model") or os.environ.get(
            "NOCHACH_LLM_MODEL", "gemini-2.5-flash"),
        "stt_configured": stt_ok,
        "stt_key_hint": _mask_key(stt_key),
        "stt_base_url": getattr(ctx.transcriber, "base_url", None) or cfg.get("stt_base_url") or os.environ.get(
            "NOCHACH_STT_BASE_URL", "https://api.openai.com/v1"),
        "stt_model": getattr(ctx.transcriber, "model", None) or cfg.get("stt_model") or os.environ.get(
            "NOCHACH_STT_MODEL", "whisper-1"),
        "ffmpeg_installed": shutil.which("ffmpeg") is not None,
    }


@router.get("/lecturer/ai-config")
def get_ai_config(ctx: Ctx = Depends(require_lecturer)):
    return _ai_config_status(ctx)


@router.post("/lecturer/ai-config")
def update_ai_config(body: AIConfigBody, ctx: Ctx = Depends(require_lecturer)):
    cfg = dict(read_ai_config(ctx.settings))
    for field_name in ("llm_api_key", "llm_base_url", "llm_model", "stt_api_key", "stt_base_url", "stt_model"):
        val = getattr(body, field_name)
        if val is not None and val.strip():
            cfg[field_name] = val.strip()
    write_ai_config(ctx.settings, cfg)
    ctx.llm = OpenAICompatibleLLM.from_settings(ctx.settings)
    ctx.transcriber = OpenAICompatibleTranscriber.from_settings(ctx.settings)
    return _ai_config_status(ctx)


# ------------------------------------------------------------------ uploads

@router.post("/lecturer/lessons/{lesson_id}/recording")
def upload_recording(lesson_id: int, background: BackgroundTasks,
                     file: UploadFile = File(...), recording_started_at: float = Form(...),
                     ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    if lesson["ended_at"] is None:
        raise HTTPException(409, "end the lesson first")
    ctype = (file.content_type or "").lower()
    if not (ctype.startswith("audio/") or ctype.startswith("video/")):
        raise HTTPException(422, "upload an audio or video file")
    dest = ctx.settings.upload_dir / f"lesson_{lesson_id}" / f"recording{safe_ext(file.filename, '.bin')}"
    save_upload(file, dest, ctx.settings.max_upload_mb)
    ctx.db.execute("UPDATE lessons SET recording_path=?, recording_name=?, recording_type=?, "
                   "recording_started_at=?, report_status='processing', report_error=NULL WHERE id=?",
                   (str(dest), file.filename, ctype, recording_started_at, lesson_id))
    background.add_task(process_report, ctx, lesson_id)
    return {"report_status": "processing"}


@router.post("/lecturer/lessons/{lesson_id}/slides")
def upload_slides(lesson_id: int, file: UploadFile = File(...), ctx: Ctx = Depends(require_lecturer)):
    get_lesson(ctx, lesson_id)
    data, ext, text = read_slides_upload(file, ctx.settings.max_pdf_mb, ctx.ocr)
    dest = ctx.settings.upload_dir / f"lesson_{lesson_id}" / f"slides{ext}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    ctx.db.execute("UPDATE lessons SET slides_path=?, slides_text=? WHERE id=?", (str(dest), text, lesson_id))
    return {"saved": True, "text_chars": len(text)}


@router.post("/lecturer/lessons/{lesson_id}/slides/summarize")
def summarize_lesson_slides(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    slides = (lesson.get("slides_text") or "").strip()
    if not slides:
        raise HTTPException(422, "upload slides with readable text first")
    topics = [t["name"] for t in lesson_topics(ctx, lesson_id)]
    try:
        summary = ctx.llm.summarize_slides(slides, topics)
    except AdapterError as exc:
        raise HTTPException(503, str(exc)) from exc
    ctx.db.execute("UPDATE lessons SET slides_summary=? WHERE id=?", (summary, lesson_id))
    updated = get_lesson(ctx, lesson_id)
    return {
        "slides_summary": updated["slides_summary"],
        "slides_summary_published": bool(updated["slides_summary_published"]),
    }


@router.post("/lecturer/lessons/{lesson_id}/slides/summary")
def publish_slides_summary(lesson_id: int, body: TopicSummary, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    summary = body.summary.strip() if body.summary is not None else (lesson.get("slides_summary") or "")
    if body.published and not summary:
        raise HTTPException(422, "no slides summary to publish")
    ctx.db.execute(
        "UPDATE lessons SET slides_summary=?, slides_summary_published=? WHERE id=?",
        (summary or None, int(body.published), lesson_id),
    )
    return {
        "lesson_id": lesson_id,
        "slides_summary": summary or None,
        "slides_summary_published": body.published,
    }


@router.post("/lecturer/lessons/{lesson_id}/report/process")
def reprocess(lesson_id: int, background: BackgroundTasks, ctx: Ctx = Depends(require_lecturer)):
    get_lesson(ctx, lesson_id)
    ctx.db.execute("UPDATE lessons SET report_status='processing', report_error=NULL WHERE id=?", (lesson_id,))
    background.add_task(process_report, ctx, lesson_id)
    return {"report_status": "processing"}


@router.get("/lecturer/lessons/{lesson_id}/recording")
def get_recording(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    if not lesson["recording_path"]:
        raise HTTPException(404, "no recording")
    return FileResponse(lesson["recording_path"], media_type=lesson["recording_type"] or None)


# ---------------------------------------------------------- background work

def _excerpt(segments: list[dict], start: float | None, end: float | None) -> str:
    if start is None:
        return ""
    end = end if end is not None else float("inf")
    return " ".join(s["text"] for s in segments if start <= s["start"] < end)


def process_report(ctx: Ctx, lesson_id: int) -> None:
    """Transcribe, summarise recording & slides, suggest topics, draft answers and focused summaries.
    Every step is independent: a failure is recorded and the rest still runs."""
    lesson = get_lesson(ctx, lesson_id)
    errors: list[str] = []
    segments: list[dict] = []
    text = ""
    if lesson["recording_path"]:
        try:
            transcript = ctx.media.transcribe_recording(
                Path(lesson["recording_path"]),
                ctx.transcriber.transcribe,
            )
            segments = transcript.get("segments") or []
            text = transcript.get("text") or " ".join(s["text"] for s in segments)
            ctx.db.execute("UPDATE lessons SET transcript_json=? WHERE id=?", (dumps(transcript), lesson_id))
        except AdapterError as exc:
            errors.append(f"transcription: {exc}")
    slides = lesson["slides_text"] or ""
    rec0 = lesson["recording_started_at"]
    topics = lesson_topics(ctx, lesson_id)

    # Suggest topic boundaries when the lecturer never pressed "Next topic".
    if len(topics) == 1 and topics[0]["auto"] and segments and rec0 is not None:
        try:
            suggested = sorted(ctx.llm.suggest_topics(segments), key=lambda t: float(t["start"]))
            with ctx.db.tx() as c:
                c.execute("DELETE FROM topics WHERE lesson_id=? AND suggested=1", (lesson_id,))
                for i, t in enumerate(suggested):
                    start = rec0 + float(t["start"])
                    end = rec0 + float(suggested[i + 1]["start"]) if i + 1 < len(suggested) else (lesson["ended_at"] or ctx.now())
                    c.execute("INSERT INTO topics (lesson_id, idx, name, started_at, ended_at, suggested) "
                              "VALUES (?,?,?,?,?,1)", (lesson_id, i + 1, str(t["name"])[:120], start, end))
        except (AdapterError, KeyError, TypeError, ValueError) as exc:
            errors.append(f"topics: {exc}")

    if text:
        try:
            summary = ctx.llm.summarize(text, [t["name"] for t in topics])
            ctx.db.execute("UPDATE lessons SET summary=? WHERE id=?", (summary, lesson_id))
        except AdapterError as exc:
            errors.append(f"summary: {exc}")

    if slides.strip():
        try:
            s_summary = ctx.llm.summarize_slides(slides, [t["name"] for t in topics])
            ctx.db.execute("UPDATE lessons SET slides_summary=? WHERE id=?", (s_summary, lesson_id))
        except AdapterError as exc:
            errors.append(f"slides summary: {exc}")

    if text or slides:
        for q in ctx.db.all("SELECT * FROM questions WHERE lesson_id=? AND answered_in_class=0 "
                            "AND status='open'", (lesson_id,)):
            try:
                draft = ctx.llm.draft_answer(q["text"], text, slides)
                ctx.db.execute("UPDATE questions SET draft=?, status='draft' WHERE id=? AND status='open'",
                               (draft, q["id"]))
            except AdapterError as exc:
                errors.append(f"draft {q['id']}: {exc}")
                break

    total = checked_in_count(ctx, lesson_id)
    for t in topics:
        n = ctx.db.scalar("SELECT COUNT(*) FROM topic_confusion WHERE topic_id=?", (t["id"],)) or 0
        if not total or n / total <= ctx.settings.topic_alert_ratio or not (text or slides):
            continue
        part = ""
        if rec0 is not None and segments:
            part = _excerpt(segments, t["started_at"] - rec0 if t["started_at"] else None,
                            (t["ended_at"] - rec0) if t["ended_at"] else None)
        try:
            summary = ctx.llm.topic_summary(t["name"], part or text, slides)
            ctx.db.execute("UPDATE topics SET summary=? WHERE id=?", (summary, t["id"]))
        except AdapterError as exc:
            errors.append(f"topic summary {t['id']}: {exc}")

    ctx.db.execute("UPDATE lessons SET report_status=?, report_error=? WHERE id=?",
                   ("partial" if errors else "done", "; ".join(errors) or None, lesson_id))


# ------------------------------------------------------------------- report

def _timeline(ctx: Ctx, lesson: dict, display_topics: list[dict]) -> list[dict]:
    start = lesson["started_at"]
    end = lesson["ended_at"] or ctx.now()
    total = checked_in_count(ctx, lesson["id"])
    rec0 = lesson["recording_started_at"]
    minutes = max(1, int((end - start) // 60) + (1 if (end - start) % 60 else 0))
    buckets = [{k: set() for k in REACTIONS} | {"any": set()} for _ in range(minutes)]
    for r in ctx.db.all("SELECT token, kind, at FROM reactions WHERE lesson_id=?", (lesson["id"],)):
        i = int((r["at"] - start) // 60)
        if 0 <= i < minutes:
            buckets[i][r["kind"]].add(r["token"])
            buckets[i]["any"].add(r["token"])
    out = []
    for i, b in enumerate(buckets):
        t = start + i * 60
        topic = next((tp for tp in display_topics if tp["started_at"] is not None and tp["started_at"] <= t + 30
                      and (tp["ended_at"] is None or t + 30 < tp["ended_at"])), None)
        offset = t - rec0 if rec0 is not None else None
        out.append({
            "minute": i, "at": t,
            "offset": round(offset, 1) if offset is not None and offset >= 0 else None,
            "topic_id": topic["id"] if topic else None,
            **{f"{k}_pct": pct(len(b[k]), total) for k in REACTIONS},
            "any_pct": pct(len(b["any"]), total),
            "peak": False,
        })
    candidates = [p for i, p in enumerate(out)
                  if p["any_pct"] >= PEAK_MIN
                  and (i == 0 or p["any_pct"] >= out[i - 1]["any_pct"])
                  and (i == len(out) - 1 or p["any_pct"] >= out[i + 1]["any_pct"])]
    for p in sorted(candidates, key=lambda p: -p["any_pct"])[:MAX_PEAKS]:
        p["peak"] = True
    return out


@router.get("/lecturer/lessons/{lesson_id}/report")
def report(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    total = checked_in_count(ctx, lesson_id)
    rec0 = lesson["recording_started_at"]
    real = lesson_topics(ctx, lesson_id)
    suggested = ctx.db.all("SELECT * FROM topics WHERE lesson_id=? AND suggested=1 ORDER BY idx", (lesson_id,))
    use_suggested = bool(suggested) and len(real) == 1 and bool(real[0]["auto"])
    display = suggested if use_suggested else real

    def topic_view(t: dict) -> dict:
        n = ctx.db.scalar("SELECT COUNT(*) FROM topic_confusion WHERE topic_id=?", (t["id"],)) or 0
        return {"id": t["id"], "name": t["name"], "suggested": bool(t["suggested"]),
                "started_at": t["started_at"], "ended_at": t["ended_at"],
                "offset": round(t["started_at"] - rec0, 1) if rec0 is not None and t["started_at"] else None,
                "confused_count": n, "confused_pct": pct(n, total),
                "over_threshold": bool(total) and n / total > ctx.settings.topic_alert_ratio,
                "summary": t["summary"], "summary_published": bool(t["summary_published"])}

    timeline = _timeline(ctx, lesson, display)
    roots = ctx.db.all("SELECT * FROM polls WHERE lesson_id=? AND id=root_id ORDER BY id", (lesson_id,))
    questions = ctx.db.all("SELECT * FROM questions WHERE lesson_id=? ORDER BY id", (lesson_id,))
    transcript = loads(lesson["transcript_json"], None)
    return {
        "lesson": {"id": lesson["id"], "title": lesson["title"], "started_at": lesson["started_at"],
                   "ended_at": lesson["ended_at"], "expected_count": lesson["expected_count"]},
        "status": lesson["report_status"],
        "error": lesson["report_error"],
        "has_recording": bool(lesson["recording_path"]),
        "recording_type": lesson["recording_type"],
        "recording_started_at": rec0,
        "has_slides": bool(lesson["slides_path"]),
        "slides_chars": len(lesson["slides_text"] or ""),
        "slides_summary": lesson.get("slides_summary"),
        "slides_summary_published": bool(lesson.get("slides_summary_published")),
        "has_transcript": transcript is not None,
        "summary": lesson["summary"],
        "checked_in": total,
        "topics": [topic_view(t) for t in display],
        "lecturer_topics": [topic_view(t) for t in real] if use_suggested else None,
        "topics_suggested": use_suggested,
        "timeline": timeline,
        "peaks": [p for p in timeline if p["peak"]],
        "questions": [{"id": q["id"], "text": q["text"], "at": q["at"], "topic_id": q["topic_id"],
                       "answered_in_class": bool(q["answered_in_class"]), "status": q["status"],
                       "draft": q["draft"], "answer": q["answer"],
                       "offset": round(q["at"] - rec0, 1) if rec0 is not None and q["at"] >= rec0 else None}
                      for q in questions],
        "polls": [{"question": r["question"], "rounds": poll_rounds(ctx, r)} for r in roots],
        "comments": ctx.db.all("SELECT id, text, at FROM comments WHERE lesson_id=? ORDER BY id", (lesson_id,)),
    }


@router.post("/lecturer/questions/{question_id}/review")
def review_draft(question_id: int, body: DraftAction, ctx: Ctx = Depends(require_lecturer)):
    q = ctx.db.one("SELECT * FROM questions WHERE id=?", (question_id,))
    if not q:
        raise HTTPException(404, "question not found")
    if body.action == "approve":
        answer = (body.answer if body.answer is not None else q["draft"] or "").strip()
        if not answer:
            raise HTTPException(422, "answer text required")
        ctx.db.execute("UPDATE questions SET status='approved', answer=? WHERE id=?", (answer, question_id))
    elif body.action == "reject":
        ctx.db.execute("UPDATE questions SET status='rejected', answer=NULL WHERE id=?", (question_id,))
    elif body.action == "next_lesson":
        ctx.db.execute("UPDATE questions SET status='next_lesson', answer=NULL WHERE id=?", (question_id,))
    else:
        ctx.db.execute("UPDATE questions SET status=?, answer=NULL WHERE id=?",
                       ("draft" if q["draft"] else "open", question_id))
    q = ctx.db.one("SELECT id, status, draft, answer FROM questions WHERE id=?", (question_id,))
    return q


@router.post("/lecturer/topics/{topic_id}/summary")
def publish_topic_summary(topic_id: int, body: TopicSummary, ctx: Ctx = Depends(require_lecturer)):
    t = ctx.db.one("SELECT * FROM topics WHERE id=?", (topic_id,))
    if not t:
        raise HTTPException(404, "topic not found")
    summary = body.summary.strip() if body.summary is not None else t["summary"]
    if body.published and not summary:
        raise HTTPException(422, "no summary to publish")
    ctx.db.execute("UPDATE topics SET summary=?, summary_published=? WHERE id=?",
                   (summary, int(body.published), topic_id))
    return {"id": topic_id, "summary": summary, "summary_published": body.published}


# --------------------------------------------------------- student lesson pages

@router.get("/student/lessons")
def student_lessons(ctx: Ctx = Depends(get_ctx)):
    return [{"id": l["id"], "title": l["title"], "started_at": l["started_at"], "live": l["ended_at"] is None}
            for l in ctx.db.all("SELECT id, title, started_at, ended_at FROM lessons ORDER BY id DESC LIMIT 50")]


@router.get("/student/lessons/{lesson_id}")
def student_lesson_page(lesson_id: int, ctx: Ctx = Depends(get_ctx)):
    lesson = get_lesson(ctx, lesson_id)
    answers = ctx.db.all("SELECT text AS question, answer FROM questions WHERE lesson_id=? AND status='approved' "
                         "ORDER BY id", (lesson_id,))
    summaries = ctx.db.all("SELECT name AS topic, summary FROM topics WHERE lesson_id=? AND summary_published=1 "
                           "AND summary IS NOT NULL ORDER BY suggested, idx", (lesson_id,))
    slides_sum = (
        lesson["slides_summary"]
        if lesson.get("slides_summary_published") and lesson.get("slides_summary")
        else None
    )
    return {"id": lesson["id"], "title": lesson["title"], "started_at": lesson["started_at"],
            "live": lesson["ended_at"] is None, "comments_open": comments_open(ctx, lesson),
            "slides_summary": slides_sum,
            "answers": answers, "summaries": summaries,
            "next_lesson_count": ctx.db.scalar("SELECT COUNT(*) FROM questions WHERE lesson_id=? AND "
                                               "status='next_lesson'", (lesson_id,)) or 0}
