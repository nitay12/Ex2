"""Lessons: start, topics, next topic, end, private access."""
from conftest import KEY


def test_lecturer_api_requires_key(env):
    assert env.client.get("/api/lecturer/live").status_code == 401
    assert env.client.get("/api/lecturer/live", headers={"X-Lecturer-Key": "wrong"}).status_code == 401
    assert env.client.get(f"/api/lecturer/live?key={KEY}").status_code == 200


def test_start_lesson_starts_broadcast_and_attendance(env):
    lesson = env.start("מבני נתונים", expected=48)
    assert lesson["title"] == "מבני נתונים"
    assert lesson["expected_count"] == 48
    assert lesson["attendance_open"] is True
    b = env.broadcast()
    assert b["active"] is True and len(b["code"]) == 6 and b["band"] == "high"


def test_lesson_without_topics_counts_as_one_topic(env):
    lesson = env.start(topics=[])
    live = env.live()
    assert len(live["topics"]) == 1
    assert live["topics"][0]["current"] is True
    env.end(lesson["id"])
    report = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/report", headers=env.lh).json()
    assert len(report["topics"]) == 1


def test_next_topic_walks_planned_topics_then_adds_new(env):
    lesson = env.start(topics=["מבוא", "רקורסיה"])
    names = [t["name"] for t in env.live()["topics"] if t["current"]]
    assert names == ["מבוא"]
    env.client.post(f"/api/lecturer/lessons/{lesson['id']}/next-topic", headers=env.lh)
    assert [t["name"] for t in env.live()["topics"] if t["current"]] == ["רקורסיה"]
    env.client.post(f"/api/lecturer/lessons/{lesson['id']}/next-topic", headers=env.lh)
    topics = env.live()["topics"]
    assert len(topics) == 3 and topics[-1]["current"]


def test_end_lesson_stops_broadcast(env):
    lesson = env.start()
    ended = env.end(lesson["id"])
    assert ended["live"] is False
    assert env.broadcast()["active"] is False
    assert env.live()["lesson"] is None


def test_starting_a_new_lesson_ends_the_running_one(env):
    first = env.start("א")
    env.clock.advance(60)
    env.start("ב")
    lessons = env.client.get("/api/lecturer/lessons", headers=env.lh).json()
    by_id = {l["id"]: l for l in lessons}
    assert by_id[first["id"]]["live"] is False
    assert env.live()["lesson"]["title"] == "ב"


def test_data_survives_restart(env, tmp_path):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    env.start("נשמר")
    env.checkin(1)
    app2 = create_app(Settings(data_dir=tmp_path, lecturer_key=KEY), clock=env.clock,
                      llm=env.llm, transcriber=env.stt)
    c2 = TestClient(app2)
    live = c2.get("/api/lecturer/live", headers=env.lh).json()
    assert live["lesson"]["title"] == "נשמר"
    assert live["attendance"]["count"] == 1
    c2.close()
    app2.state.ctx.db.close()


def test_pages_are_served(env):
    for path in ("/", "/lecturer", "/projector", "/diag", "/lecturer/report", "/lecturer/homework"):
        r = env.client.get(path)
        assert r.status_code == 200 and 'dir="rtl"' in r.text, path
        assert r.headers.get("referrer-policy") == "no-referrer"
    for asset in ("app.css", "common.js", "offline.js", "modem.js", "student.js", "diag.js",
                  "lecturer.js", "projector.js", "report.js", "homework.js"):
        assert env.client.get(f"/static/{asset}").status_code == 200, asset
    sw = env.client.get("/sw.js")
    assert sw.status_code == 200 and sw.headers.get("service-worker-allowed") == "/"
    assert env.client.get("/api/health").json()["ok"] is True
