"""Token-gated anonymous participation (polls, reactions, topic confusion,
questions, comments) and the matching lecturer controls."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..adapters.llm import AdapterError
from ..context import (Ctx, TokenInfo, comments_open, current_topic, get_ctx, get_lesson,
                       lesson_topics, require_lecturer, require_token)
from ..live import CHOICES, CONFIDENCE, REACTIONS, checked_in_count, poll_rounds

router = APIRouter(prefix="/api")


class OpenPoll(BaseModel):
    question: str = Field(default="", max_length=300)


class Reveal(BaseModel):
    revealed: bool = True


class Answer(BaseModel):
    choice: str
    confidence: str | None = None


class Reaction(BaseModel):
    kind: str


class Confused(BaseModel):
    confused: bool = True


class QuestionIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class Answered(BaseModel):
    answered: bool = True


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def _live_lesson(ctx: Ctx, lesson_id: int) -> dict:
    lesson = get_lesson(ctx, lesson_id)
    if lesson["ended_at"] is not None:
        raise HTTPException(409, "lesson ended")
    return lesson


# ------------------------------------------------------------------- polls

def _poll(ctx: Ctx, poll_id: int) -> dict:
    poll = ctx.db.one("SELECT * FROM polls WHERE id=?", (poll_id,))
    if not poll:
        raise HTTPException(404, "poll not found")
    return poll


def _create_poll(ctx: Ctx, lesson_id: int, question: str, root_id: int | None, round_: int) -> dict:
    now = ctx.now()
    topic = current_topic(ctx, lesson_id)
    with ctx.db.tx() as c:
        c.execute("UPDATE polls SET closed_at=? WHERE lesson_id=? AND closed_at IS NULL", (now, lesson_id))
        cur = c.execute("INSERT INTO polls (lesson_id, topic_id, question, root_id, round, opened_at) "
                        "VALUES (?,?,?,?,?,?)",
                        (lesson_id, topic["id"] if topic else None, question, root_id, round_, now))
        pid = cur.lastrowid
        if root_id is None:
            c.execute("UPDATE polls SET root_id=? WHERE id=?", (pid, pid))
    return _poll(ctx, pid)


def _poll_view(ctx: Ctx, poll: dict) -> dict:
    return {"rounds": poll_rounds(ctx, poll), "current_id": poll["id"],
            "checked_in": checked_in_count(ctx, poll["lesson_id"])}


@router.post("/lecturer/lessons/{lesson_id}/polls")
def open_poll(lesson_id: int, body: OpenPoll, ctx: Ctx = Depends(require_lecturer)):
    _live_lesson(ctx, lesson_id)
    return _poll_view(ctx, _create_poll(ctx, lesson_id, body.question.strip(), None, 1))


@router.post("/lecturer/polls/{poll_id}/again")
def ask_again(poll_id: int, ctx: Ctx = Depends(require_lecturer)):
    first = _poll(ctx, poll_id)
    _live_lesson(ctx, first["lesson_id"])
    last_round = ctx.db.scalar("SELECT MAX(round) FROM polls WHERE root_id=?", (first["root_id"],))
    return _poll_view(ctx, _create_poll(ctx, first["lesson_id"], first["question"],
                                        first["root_id"], last_round + 1))


@router.post("/lecturer/polls/{poll_id}/close")
def close_poll(poll_id: int, ctx: Ctx = Depends(require_lecturer)):
    poll = _poll(ctx, poll_id)
    ctx.db.execute("UPDATE polls SET closed_at=COALESCE(closed_at, ?) WHERE id=?", (ctx.now(), poll_id))
    return _poll_view(ctx, poll)


@router.post("/lecturer/polls/{poll_id}/reveal")
def reveal_poll(poll_id: int, body: Reveal, ctx: Ctx = Depends(require_lecturer)):
    poll = _poll(ctx, poll_id)
    ctx.db.execute("UPDATE polls SET revealed=? WHERE id=?", (int(body.revealed), poll_id))
    return _poll_view(ctx, poll)


@router.post("/polls/{poll_id}/answer")
def answer_poll(poll_id: int, body: Answer, tok: TokenInfo = Depends(require_token),
                ctx: Ctx = Depends(get_ctx)):
    poll = _poll(ctx, poll_id)
    if poll["lesson_id"] != tok.lesson_id:
        raise HTTPException(403, "token is for another lesson")
    if poll["closed_at"] is not None:
        raise HTTPException(409, "poll closed")
    if body.choice not in CHOICES:
        raise HTTPException(422, "choice must be A-D")
    if body.confidence is not None and body.confidence not in CONFIDENCE:
        raise HTTPException(422, "bad confidence")
    ctx.db.execute(
        "INSERT INTO poll_answers (poll_id, token, choice, confidence) VALUES (?,?,?,?) "
        "ON CONFLICT(poll_id, token) DO UPDATE SET choice=excluded.choice, confidence=excluded.confidence",
        (poll_id, tok.token, body.choice, body.confidence))
    return {"saved": True, "choice": body.choice, "confidence": body.confidence}


# --------------------------------------------------------------- reactions

@router.post("/reactions")
def react(body: Reaction, tok: TokenInfo = Depends(require_token), ctx: Ctx = Depends(get_ctx)):
    if body.kind not in REACTIONS:
        raise HTTPException(422, "unknown reaction")
    _live_lesson(ctx, tok.lesson_id)
    now = ctx.now()
    topic = current_topic(ctx, tok.lesson_id)
    cur = ctx.db.execute(
        "INSERT OR IGNORE INTO reactions (lesson_id, token, kind, minute, at, topic_id) VALUES (?,?,?,?,?,?)",
        (tok.lesson_id, tok.token, body.kind, int(now // 60), now, topic["id"] if topic else None))
    return {"received": True, "counted": cur.rowcount == 1, "kind": body.kind}


@router.post("/topics/{topic_id}/confused")
def mark_topic(topic_id: int, body: Confused, tok: TokenInfo = Depends(require_token),
               ctx: Ctx = Depends(get_ctx)):
    topic = ctx.db.one("SELECT * FROM topics WHERE id=?", (topic_id,))
    if not topic or topic["lesson_id"] != tok.lesson_id or topic["started_at"] is None:
        raise HTTPException(404, "topic not found")
    _live_lesson(ctx, tok.lesson_id)
    now = ctx.now()
    if body.confused:
        ctx.db.execute("INSERT OR IGNORE INTO topic_confusion (topic_id, token, at) VALUES (?,?,?)",
                       (topic_id, tok.token, now))
        n = ctx.db.scalar("SELECT COUNT(*) FROM topic_confusion WHERE topic_id=?", (topic_id,))
        total = checked_in_count(ctx, tok.lesson_id)
        if total and n / total > ctx.settings.topic_alert_ratio:
            ctx.db.execute("UPDATE topics SET alert_at=COALESCE(alert_at, ?) WHERE id=?", (now, topic_id))
    else:
        ctx.db.execute("DELETE FROM topic_confusion WHERE topic_id=? AND token=?", (topic_id, tok.token))
    return {"topic_id": topic_id, "confused": body.confused}


# --------------------------------------------------------------- questions

@router.post("/questions")
def ask(body: QuestionIn, tok: TokenInfo = Depends(require_token), ctx: Ctx = Depends(get_ctx)):
    lesson = _live_lesson(ctx, tok.lesson_id)
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "empty question")
    topic = current_topic(ctx, lesson["id"])
    names = [t["name"] for t in lesson_topics(ctx, lesson["id"]) if t["started_at"] is not None]
    context = f"Lesson: {lesson['title']}\nTopics so far: {', '.join(names)}\n"
    if lesson["slides_text"]:
        context += f"Slides:\n{lesson['slides_text']}"
    try:
        clarification = ctx.llm.clarify(text, topic["name"] if topic else "", context)
    except AdapterError:
        clarification = None
    cur = ctx.db.execute(
        "INSERT INTO questions (lesson_id, topic_id, text, at, clarification) VALUES (?,?,?,?,?)",
        (lesson["id"], topic["id"] if topic else None, text, ctx.now(), clarification))
    return {"id": cur.lastrowid, "clarification": clarification,
            "notice": "השאלה תחכה לסוף הנושא הנוכחי, ואז המרצה עשוי לענות עליה."}


def _question_view(q: dict) -> dict:
    return {"id": q["id"], "text": q["text"], "at": q["at"], "topic_id": q["topic_id"],
            "answered_in_class": bool(q["answered_in_class"]), "group_label": q["group_label"],
            "status": q["status"], "draft": q["draft"], "answer": q["answer"]}


def _regroup(ctx: Ctx, lesson: dict) -> None:
    """Group open questions with the LLM, at most once per interval."""
    now = ctx.now()
    last = lesson["questions_grouped_at"]
    if last is not None and now - last < ctx.settings.grouping_interval_s:
        return
    open_qs = ctx.db.all("SELECT id, text, grouped FROM questions WHERE lesson_id=? AND answered_in_class=0 "
                         "ORDER BY id", (lesson["id"],))
    if len(open_qs) < 2 or all(q["grouped"] for q in open_qs):
        return
    ctx.db.execute("UPDATE lessons SET questions_grouped_at=? WHERE id=?", (now, lesson["id"]))
    try:
        groups = ctx.llm.group_questions([{"id": q["id"], "text": q["text"]} for q in open_qs])
        valid_ids = {q["id"] for q in open_qs}
        with ctx.db.tx() as c:
            for g in groups:
                label = str(g.get("label") or "").strip()[:80] or "שונות"
                for qid in g.get("ids") or []:
                    try:
                        qid = int(qid)
                    except (TypeError, ValueError):
                        continue
                    if qid in valid_ids:
                        c.execute("UPDATE questions SET group_label=?, grouped=1 WHERE id=?", (label, qid))
            c.execute("UPDATE lessons SET grouping_status='ok' WHERE id=?", (lesson["id"],))
    except (AdapterError, AttributeError, TypeError, ValueError):
        ctx.db.execute("UPDATE lessons SET grouping_status='failed' WHERE id=?", (lesson["id"],))


@router.get("/lecturer/lessons/{lesson_id}/questions")
def lecturer_questions(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    lesson = get_lesson(ctx, lesson_id)
    if lesson["ended_at"] is None:
        _regroup(ctx, lesson)
        lesson = get_lesson(ctx, lesson_id)
    qs = [_question_view(q) for q in
          ctx.db.all("SELECT * FROM questions WHERE lesson_id=? ORDER BY id", (lesson_id,))]
    open_qs = [q for q in qs if not q["answered_in_class"]]
    groups: dict[str, list] = {}
    for q in open_qs:
        if q["group_label"]:
            groups.setdefault(q["group_label"], []).append(q)
    status = lesson["grouping_status"]
    return {
        "grouping_status": status,  # none | ok | failed -> UI shows the plain list unless ok
        "groups": [{"label": k, "questions": v} for k, v in groups.items()] if status == "ok" else [],
        "ungrouped": [q for q in open_qs if not q["group_label"]] if status == "ok" else open_qs,
        "answered": [q for q in qs if q["answered_in_class"]],
        "all": qs,
    }


@router.post("/lecturer/questions/{question_id}/answered")
def mark_answered(question_id: int, body: Answered, ctx: Ctx = Depends(require_lecturer)):
    if not ctx.db.one("SELECT id FROM questions WHERE id=?", (question_id,)):
        raise HTTPException(404, "question not found")
    ctx.db.execute("UPDATE questions SET answered_in_class=? WHERE id=?", (int(body.answered), question_id))
    return {"id": question_id, "answered_in_class": body.answered}


# ---------------------------------------------------------------- comments

@router.post("/lessons/{lesson_id}/comments")
def comment(lesson_id: int, body: CommentIn, tok: TokenInfo = Depends(require_token),
            ctx: Ctx = Depends(get_ctx)):
    if tok.lesson_id != lesson_id:
        raise HTTPException(403, "token is for another lesson")
    lesson = get_lesson(ctx, lesson_id)
    if not comments_open(ctx, lesson):
        raise HTTPException(409, "comments closed")
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "empty comment")
    ctx.db.execute("INSERT INTO comments (lesson_id, text, at) VALUES (?,?,?)", (lesson_id, text, ctx.now()))
    return {"saved": True}


@router.get("/lecturer/lessons/{lesson_id}/comments")
def lecturer_comments(lesson_id: int, ctx: Ctx = Depends(require_lecturer)):
    get_lesson(ctx, lesson_id)
    return ctx.db.all("SELECT id, text, at FROM comments WHERE lesson_id=? ORDER BY id", (lesson_id,))
