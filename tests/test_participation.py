"""Lesson tokens, polls, reactions, topic confusion, questions and comments."""


def test_participation_requires_a_lesson_token(env):
    lesson = env.start()
    poll = env.client.post(f"/api/lecturer/lessons/{lesson['id']}/polls", headers=env.lh, json={}).json()
    assert env.client.post("/api/reactions", json={"kind": "confused"}).status_code == 401
    assert env.client.post("/api/questions", json={"text": "?"}).status_code == 401
    assert env.client.post(f"/api/polls/{poll['current_id']}/answer", json={"choice": "A"}).status_code == 401
    assert env.client.post(f"/api/lessons/{lesson['id']}/comments", json={"text": "x"}).status_code == 401
    bad = {"X-Lesson-Token": "made-up"}
    assert env.client.post("/api/reactions", headers=bad, json={"kind": "confused"}).status_code == 401


def test_token_from_previous_lesson_cannot_vote_in_new_one(env):
    env.start("א")
    old = env.token(1)
    lesson2 = env.start("ב")
    poll = env.client.post(f"/api/lecturer/lessons/{lesson2['id']}/polls", headers=env.lh, json={}).json()
    r = env.client.post(f"/api/polls/{poll['current_id']}/answer", headers=old, json={"choice": "A"})
    assert r.status_code == 403


# ---------------------------------------------------------------- polls

def test_quick_poll_flow(env):
    lesson = env.start()
    t1, t2 = env.token(1), env.token(2)
    poll = env.client.post(f"/api/lecturer/lessons/{lesson['id']}/polls", headers=env.lh, json={}).json()
    pid = poll["current_id"]
    student = env.client.get("/api/student/live", headers=t1).json()
    assert student["poll"]["id"] == pid and student["revealed"] is None

    env.client.post(f"/api/polls/{pid}/answer", headers=t1, json={"choice": "A", "confidence": "guess"})
    env.client.post(f"/api/polls/{pid}/answer", headers=t1, json={"choice": "B", "confidence": "sure"})  # change
    env.client.post(f"/api/polls/{pid}/answer", headers=t2, json={"choice": "B"})
    rounds = env.live()["poll"]["rounds"]
    counts = rounds[0]["counts"]
    assert rounds[0]["total"] == 2  # each student counts once
    assert counts["A"]["count"] == 0 and counts["B"]["count"] == 2
    assert counts["B"]["sure"] == 1 and counts["B"]["none"] == 1

    # students see results only after reveal
    assert env.client.get("/api/student/live", headers=t2).json()["revealed"] is None
    env.client.post(f"/api/lecturer/polls/{pid}/close", headers=env.lh)
    r = env.client.post(f"/api/polls/{pid}/answer", headers=t1, json={"choice": "C"})
    assert r.status_code == 409
    env.client.post(f"/api/lecturer/polls/{pid}/reveal", headers=env.lh, json={"revealed": True})
    revealed = env.client.get("/api/student/live", headers=t2).json()["revealed"]
    assert revealed["rounds"][0]["counts"]["B"]["count"] == 2


def test_poll_validation(env):
    lesson = env.start()
    t = env.token(1)
    pid = env.client.post(f"/api/lecturer/lessons/{lesson['id']}/polls", headers=env.lh,
                          json={"question": "מה?"}).json()["current_id"]
    assert env.client.post(f"/api/polls/{pid}/answer", headers=t, json={"choice": "E"}).status_code == 422
    assert env.client.post(f"/api/polls/{pid}/answer", headers=t,
                           json={"choice": "A", "confidence": "maybe"}).status_code == 422
    assert env.client.get("/api/student/live", headers=t).json()["poll"]["question"] == "מה?"


def test_ask_again_shows_rounds_side_by_side(env):
    lesson = env.start()
    t = env.token(1)
    pid = env.client.post(f"/api/lecturer/lessons/{lesson['id']}/polls", headers=env.lh,
                          json={"question": "Q"}).json()["current_id"]
    env.client.post(f"/api/polls/{pid}/answer", headers=t, json={"choice": "A"})
    again = env.client.post(f"/api/lecturer/polls/{pid}/again", headers=env.lh).json()
    pid2 = again["current_id"]
    assert pid2 != pid
    env.client.post(f"/api/polls/{pid2}/answer", headers=t, json={"choice": "C"})
    rounds = env.live()["poll"]["rounds"]
    assert [r["round"] for r in rounds] == [1, 2]
    assert rounds[0]["open"] is False and rounds[1]["open"] is True
    assert rounds[0]["counts"]["A"]["count"] == 1 and rounds[1]["counts"]["C"]["count"] == 1
    assert rounds[1]["question"] == "Q"


def test_poll_custom_options_broadcast_to_students_and_projector(env):
    lesson = env.start()
    t = env.token(1)
    poll = env.client.post(
        f"/api/lecturer/lessons/{lesson['id']}/polls",
        headers=env.lh,
        json={"question": "הבנתם?", "options": {"A": "כן", "B": "לא", "C": "חלקית"}},
    ).json()
    pid = poll["current_id"]
    student_poll = env.client.get("/api/student/live", headers=t).json()["poll"]
    assert student_poll["options"] == {"A": "כן", "B": "לא", "C": "חלקית"}

    env.client.post(f"/api/polls/{pid}/answer", headers=t, json={"choice": "A"})
    env.client.post(f"/api/lecturer/polls/{pid}/reveal", headers=env.lh, json={"revealed": True})
    proj = env.client.get("/api/projector/state", headers=env.lh).json()
    assert proj["poll"]["options"] == {"A": "כן", "B": "לא", "C": "חלקית"}
    assert proj["poll"]["rounds"][0]["options"] == {"A": "כן", "B": "לא", "C": "חלקית"}

    again = env.client.post(f"/api/lecturer/polls/{pid}/again", headers=env.lh).json()
    assert again["rounds"][1]["options"] == {"A": "כן", "B": "לא", "C": "חלקית"}


# ------------------------------------------------------------ reactions

def test_reactions_are_percent_of_checked_in_over_last_minute(env):
    env.start()
    tokens = [env.token(n) for n in range(1, 11)]
    for t in tokens[:2]:
        r = env.client.post("/api/reactions", headers=t, json={"kind": "confused"})
        assert r.json()["received"] is True
    for _ in range(5):  # repeated tapping
        env.client.post("/api/reactions", headers=tokens[0], json={"kind": "confused"})
    reactions = env.live()["reactions"]
    assert reactions["confused"]["count"] == 2
    assert reactions["confused"]["pct"] == 0.2
    assert reactions["confused"]["highlight"] is True  # > 15%
    assert reactions["slower"]["pct"] == 0
    env.clock.advance(61)
    assert env.live()["reactions"]["confused"]["count"] == 0


def test_reaction_counted_once_per_token_per_minute(env):
    env.start()
    t = env.token(1)
    first = env.client.post("/api/reactions", headers=t, json={"kind": "slower"}).json()
    second = env.client.post("/api/reactions", headers=t, json={"kind": "slower"}).json()
    assert first["counted"] is True and second["counted"] is False and second["received"] is True
    env.clock.advance(60)
    assert env.client.post("/api/reactions", headers=t, json={"kind": "slower"}).json()["counted"] is True


def test_confused_not_highlighted_at_or_below_15_percent(env):
    env.start()
    tokens = [env.token(n) for n in range(1, 11)]
    env.client.post("/api/reactions", headers=tokens[0], json={"kind": "confused"})
    assert env.live()["reactions"]["confused"]["highlight"] is False


def test_unknown_reaction_rejected(env):
    env.start()
    assert env.client.post("/api/reactions", headers=env.token(1), json={"kind": "boo"}).status_code == 422


# ------------------------------------------------------- topic confusion

def test_topic_alert_over_30_percent(env):
    env.start(topics=["מבוא", "רקורסיה"])
    tokens = [env.token(n) for n in range(1, 11)]
    topics = env.client.get("/api/student/live", headers=tokens[0]).json()["topics"]
    assert [t["name"] for t in topics] == ["מבוא"]  # only topics already taught
    assert "confused_pct" not in topics[0]
    tid = topics[0]["id"]
    for t in tokens[:3]:
        env.client.post(f"/api/topics/{tid}/confused", headers=t, json={"confused": True})
    assert env.live()["alerts"] == []  # 30% is not over 30%
    env.client.post(f"/api/topics/{tid}/confused", headers=tokens[3], json={"confused": True})
    alerts = env.live()["alerts"]
    assert len(alerts) == 1 and alerts[0]["topic"] == "מבוא"
    mine = env.client.get("/api/student/live", headers=tokens[3]).json()["topics"][0]
    assert mine["i_marked"] is True
    env.client.post(f"/api/topics/{tid}/confused", headers=tokens[3], json={"confused": False})
    assert env.live()["alerts"] == []


# ------------------------------------------------------------ questions

def test_question_gets_private_clarification_and_notice(env):
    lesson = env.start()
    t = env.token(1)
    r = env.client.post("/api/questions", headers=t, json={"text": "מה זה רקורסיה?"}).json()
    assert r["clarification"] == env.llm.clarification
    assert "סוף הנושא" in r["notice"]
    qs = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/questions", headers=env.lh).json()
    assert qs["all"][0]["text"] == "מה זה רקורסיה?"
    # questions never reach other students
    assert "רקורסיה" not in env.client.get("/api/student/live", headers=env.token(2)).text


def test_question_saved_when_clarification_fails(env):
    lesson = env.start()
    env.llm.fail.add("clarify")
    r = env.client.post("/api/questions", headers=env.token(1), json={"text": "שאלה"})
    assert r.status_code == 200 and r.json()["clarification"] is None
    qs = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/questions", headers=env.lh).json()
    assert len(qs["all"]) == 1


def test_questions_grouped_about_once_a_minute(env):
    lesson = env.start()
    t = env.token(1)
    for text in ("א?", "ב?"):
        env.client.post("/api/questions", headers=t, json={"text": text})
    url = f"/api/lecturer/lessons/{lesson['id']}/questions"
    qs = env.client.get(url, headers=env.lh).json()
    assert qs["grouping_status"] == "ok"
    assert len(qs["groups"]) == 1 and len(qs["groups"][0]["questions"]) == 2
    env.client.post("/api/questions", headers=t, json={"text": "ג?"})
    qs = env.client.get(url, headers=env.lh).json()
    assert len(qs["ungrouped"]) == 1  # not regrouped yet
    calls = sum(1 for c in env.llm.calls if c[0] == "group_questions")
    env.clock.advance(60)
    qs = env.client.get(url, headers=env.lh).json()
    assert sum(1 for c in env.llm.calls if c[0] == "group_questions") == calls + 1
    assert qs["ungrouped"] == [] and len(qs["groups"][0]["questions"]) == 3


def test_plain_list_when_grouping_fails(env):
    lesson = env.start()
    env.llm.fail.add("group_questions")
    t = env.token(1)
    for text in ("א?", "ב?"):
        env.client.post("/api/questions", headers=t, json={"text": text})
    qs = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/questions", headers=env.lh).json()
    assert qs["grouping_status"] == "failed"
    assert qs["groups"] == [] and len(qs["ungrouped"]) == 2


def test_mark_question_answered_in_class(env):
    lesson = env.start()
    qid = env.client.post("/api/questions", headers=env.token(1), json={"text": "א?"}).json()["id"]
    env.client.post(f"/api/lecturer/questions/{qid}/answered", headers=env.lh, json={"answered": True})
    qs = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/questions", headers=env.lh).json()
    assert qs["answered"][0]["id"] == qid and qs["ungrouped"] == []
    assert env.live()["open_questions"] == 0


def test_questions_are_anonymous(env):
    lesson = env.start()
    env.client.post("/api/questions", headers=env.token(1), json={"text": "א?"})
    text = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/questions", headers=env.lh).text
    assert "סטודנט 1" not in text and "device-0001" not in text and "token" not in text


# ------------------------------------------------------------- comments

def test_comments_stay_open_across_lessons_and_accept_checked_in_student_id(env):
    from conftest import make_id

    lesson = env.start("א")
    t = env.token(1)
    assert env.client.post(f"/api/lessons/{lesson['id']}/comments", headers=t, json={"text": "תוך כדי"}).status_code == 200
    env.end(lesson["id"])
    env.clock.advance(3600 * 24)
    assert env.client.post(f"/api/lessons/{lesson['id']}/comments", headers=t, json={"text": "אחרי"}).status_code == 200

    # Starting a new lesson MUST NOT close past-lesson comments
    env.start("ב")
    page = env.client.get(f"/api/student/lessons/{lesson['id']}").json()
    assert page["comments_open"] is True
    assert env.client.post(f"/api/lessons/{lesson['id']}/comments", headers=t, json={"text": "גם אחרי שיעור ב"}).status_code == 200

    # Offline/delayed sync works with checked-in student_id even without lesson token (and deduplicates client_id)
    sid1 = make_id(10000001)
    sid_absent = make_id(10000099)
    r1 = env.client.post(
        f"/api/lessons/{lesson['id']}/comments",
        json={"text": "הערה מסונכרנת אופליין", "student_id": sid1, "client_id": "offline-uuid-1"},
    )
    assert r1.status_code == 200 and r1.json()["deduplicated"] is False
    r_dup = env.client.post(
        f"/api/lessons/{lesson['id']}/comments",
        json={"text": "הערה מסונכרנת אופליין", "student_id": sid1, "client_id": "offline-uuid-1"},
    )
    assert r_dup.status_code == 200 and r_dup.json()["deduplicated"] is True

    # Student who did NOT check into lesson 1 is rejected; invalid ID is 422
    assert env.client.post(
        f"/api/lessons/{lesson['id']}/comments",
        json={"text": "לא הייתי", "student_id": sid_absent},
    ).status_code == 403
    assert env.client.post(
        f"/api/lessons/{lesson['id']}/comments",
        json={"text": "לא תקין", "student_id": "123"},
    ).status_code == 422

    comments = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/comments", headers=env.lh).json()
    assert [c["text"] for c in comments] == ["תוך כדי", "אחרי", "גם אחרי שיעור ב", "הערה מסונכרנת אופליין"]
    assert all(sid1 not in str(c) for c in comments)
