"""Read models shared by the lecturer dashboard, student page, projector and report."""
from __future__ import annotations

from .context import Ctx, checked_in_count, lesson_topics, loads, pct

CHOICES = ("A", "B", "C", "D")
CONFIDENCE = ("guess", "fairly", "sure")
REACTIONS = ("confused", "slower", "example")


def poll_results(ctx: Ctx, poll: dict) -> dict:
    rows = ctx.db.all("SELECT choice, confidence FROM poll_answers WHERE poll_id=?", (poll["id"],))
    counts = {c: {"count": 0, "guess": 0, "fairly": 0, "sure": 0, "none": 0} for c in CHOICES}
    for r in rows:
        bucket = counts[r["choice"]]
        bucket["count"] += 1
        bucket[r["confidence"] if r["confidence"] in CONFIDENCE else "none"] += 1
    return {
        "id": poll["id"],
        "root_id": poll["root_id"],
        "round": poll["round"],
        "question": poll["question"],
        "options": loads(poll["options_json"], {}),
        "open": poll["closed_at"] is None,
        "revealed": bool(poll["revealed"]),
        "total": len(rows),
        "counts": counts,
    }


def poll_rounds(ctx: Ctx, poll: dict, revealed_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM polls WHERE root_id=?"
    if revealed_only:
        sql += " AND revealed=1"
    return [poll_results(ctx, p) for p in ctx.db.all(sql + " ORDER BY round", (poll["root_id"],))]


def latest_poll(ctx: Ctx, lesson_id: int) -> dict | None:
    return ctx.db.one("SELECT * FROM polls WHERE lesson_id=? ORDER BY id DESC LIMIT 1", (lesson_id,))


def open_poll(ctx: Ctx, lesson_id: int) -> dict | None:
    return ctx.db.one("SELECT * FROM polls WHERE lesson_id=? AND closed_at IS NULL "
                      "ORDER BY id DESC LIMIT 1", (lesson_id,))


def revealed_poll(ctx: Ctx, lesson_id: int) -> dict | None:
    return ctx.db.one("SELECT * FROM polls WHERE lesson_id=? AND revealed=1 "
                      "ORDER BY id DESC LIMIT 1", (lesson_id,))


def reaction_stats(ctx: Ctx, lesson_id: int, now: float) -> dict:
    """Share of checked-in students who sent each reaction during the last minute."""
    total = checked_in_count(ctx, lesson_id)
    since = now - ctx.settings.reaction_window_s
    out = {}
    for kind in REACTIONS:
        n = ctx.db.scalar(
            "SELECT COUNT(DISTINCT token) FROM reactions WHERE lesson_id=? AND kind=? AND at>?",
            (lesson_id, kind, since)) or 0
        share = pct(n, total)
        out[kind] = {"count": n, "pct": share,
                     "highlight": kind == "confused" and share > ctx.settings.reaction_highlight}
    return out


def topic_stats(ctx: Ctx, lesson_id: int, token: str | None = None) -> list[dict]:
    total = checked_in_count(ctx, lesson_id)
    out = []
    for t in lesson_topics(ctx, lesson_id):
        n = ctx.db.scalar("SELECT COUNT(*) FROM topic_confusion WHERE topic_id=?", (t["id"],)) or 0
        share = pct(n, total)
        item = {
            "id": t["id"], "idx": t["idx"], "name": t["name"],
            "started": t["started_at"] is not None,
            "current": t["started_at"] is not None and t["ended_at"] is None,
            "started_at": t["started_at"], "ended_at": t["ended_at"],
            "confused_count": n, "confused_pct": share,
            "alert": share > ctx.settings.topic_alert_ratio,
            "alert_at": t["alert_at"],
        }
        if token is not None:
            item["i_marked"] = bool(ctx.db.scalar(
                "SELECT 1 FROM topic_confusion WHERE topic_id=? AND token=?", (t["id"], token)))
        out.append(item)
    return out


def _norm_name(name: str) -> str:
    return " ".join((name or "").split()).lower()


def match_lesson_roster(roster: list[dict], checkins: list[dict]) -> dict:
    """Compare imported lesson roster against checked-in students (matching by ID or name)."""
    checked_ids = {c["student_id"] for c in checkins if c.get("student_id")}
    checked_names = {_norm_name(c["name"]) for c in checkins if c.get("name")}
    present: list[dict] = []
    missing: list[dict] = []
    for r in roster:
        sid = r.get("student_id") or ""
        norm = _norm_name(r.get("name") or "")
        is_here = (bool(sid) and sid in checked_ids) or (bool(norm) and norm in checked_names)
        entry = {"student_id": sid, "name": r["name"]}
        if is_here:
            present.append(entry)
        else:
            missing.append(entry)
    return {"total": len(roster), "present": present, "missing": missing}
