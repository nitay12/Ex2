"""QR fallback and projector view."""
from urllib.parse import parse_qs, urlparse

from conftest import make_id


def _qr_code(env) -> str:
    state = env.client.get("/api/projector/state", headers=env.lh).json()
    assert state["mode"] == "qr", state
    return parse_qs(urlparse(state["qr"]["url"]).query)["qr"][0]


def _qr_checkin(env, n, ticket):
    return env.client.post("/api/checkin", json={
        "student_id": make_id(10000000 + n), "name": f"סטודנט {n}", "device_id": f"device-{n:04d}",
        "method": "qr", "qr_ticket": ticket}).json()


def test_projector_requires_key_and_is_idle_by_default(env):
    env.start()
    assert env.client.get("/api/projector/state").status_code == 401
    assert env.client.get("/api/projector/state", headers=env.lh).json()["mode"] == "idle"
    assert env.client.get("/api/projector/qr.svg", headers=env.lh).status_code == 404


def test_projector_never_shows_attendance_flags_or_questions(env):
    env.start()
    env.checkin(1, device="same-device-1")
    tok = env.token(2)
    env.client.post("/api/questions", headers=tok, json={"text": "שאלה סודית"})
    text = env.client.get("/api/projector/state", headers=env.lh).text
    for word in ("attendance", "flag", "שאלה סודית", "student", "סטודנט"):
        assert word not in text


def test_qr_check_in_marked_qr(env):
    lesson = env.start()
    env.client.post(f"/api/lecturer/lessons/{lesson['id']}/qr", headers=env.lh, json={"open": True})
    assert env.client.get("/api/projector/qr.svg", headers=env.lh).headers["content-type"].startswith("image/svg")
    redeem = env.client.post("/api/qr/redeem", json={"code": _qr_code(env)}).json()
    assert redeem["status"] == "ok"
    res = _qr_checkin(env, 1, redeem["ticket"])
    assert res["status"] == "ok" and res["method"] == "qr" and res["token"]
    att = env.live()["attendance"]
    assert att["by_qr"] == 1 and att["by_sound"] == 0
    rows = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/attendance", headers=env.lh).json()["rows"]
    assert rows[0]["Method"] == "QR"


def test_qr_code_changes_every_few_seconds_and_expires(env):
    lesson = env.start()
    env.client.post(f"/api/lecturer/lessons/{lesson['id']}/qr", headers=env.lh, json={"open": True})
    code = _qr_code(env)
    env.clock.advance(10)
    assert _qr_code(env) != code
    assert env.client.post("/api/qr/redeem", json={"code": code}).json()["status"] == "ok"
    env.clock.advance(20)
    assert env.client.post("/api/qr/redeem", json={"code": code}).json()["status"] == "expired"


def test_loopback_base_url_is_swapped_for_lan_address(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "lan_ip", lambda: "192.168.1.20")
    assert config.phone_reachable_base("http://localhost:8000") == "http://192.168.1.20:8000"
    assert config.phone_reachable_base("http://127.0.0.1:47200") == "http://192.168.1.20:47200"
    assert config.phone_reachable_base("https://nochach.test") == "https://nochach.test"
    monkeypatch.setattr(config, "lan_ip", lambda: None)
    assert config.phone_reachable_base("http://localhost:8000") == "http://localhost:8000"


def test_qr_ticket_gives_time_for_first_time_setup_but_is_single_use(env):
    lesson = env.start()
    env.client.post(f"/api/lecturer/lessons/{lesson['id']}/qr", headers=env.lh, json={"open": True})
    ticket = env.client.post("/api/qr/redeem", json={"code": _qr_code(env)}).json()["ticket"]
    env.clock.advance(90)  # typing ID and name
    assert _qr_checkin(env, 1, ticket)["status"] == "ok"
    assert _qr_checkin(env, 2, ticket)["status"] == "qr_expired"


def test_qr_code_not_redeemable_when_qr_hidden(env):
    lesson = env.start()
    env.client.post(f"/api/lecturer/lessons/{lesson['id']}/qr", headers=env.lh, json={"open": True})
    code = _qr_code(env)
    env.client.post(f"/api/lecturer/lessons/{lesson['id']}/qr", headers=env.lh, json={"open": False})
    assert env.client.post("/api/qr/redeem", json={"code": code}).json()["status"] == "expired"


def test_qr_appears_automatically_5_minutes_before_end(env):
    env.start(duration=60)
    env.clock.advance(54 * 60)
    assert env.client.get("/api/projector/state", headers=env.lh).json()["mode"] == "idle"
    env.clock.advance(60)
    state = env.client.get("/api/projector/state", headers=env.lh).json()
    assert state["mode"] == "qr" and state["qr"]["final"] is True
    # attendance window is long closed, but the final QR still lets a student in (as late)
    ticket = env.client.post("/api/qr/redeem", json={"code": _qr_code(env)}).json()["ticket"]
    res = _qr_checkin(env, 1, ticket)
    assert res["status"] == "ok" and res["late"] is True


def test_projector_shows_revealed_poll_only(env):
    lesson = env.start()
    poll = env.client.post(f"/api/lecturer/lessons/{lesson['id']}/polls", headers=env.lh,
                           json={"question": "כמה זה 2+2?"}).json()
    assert env.client.get("/api/projector/state", headers=env.lh).json()["mode"] == "idle"
    env.client.post(f"/api/lecturer/polls/{poll['current_id']}/reveal", headers=env.lh, json={"revealed": True})
    state = env.client.get("/api/projector/state", headers=env.lh).json()
    assert state["mode"] == "poll" and state["poll"]["question"] == "כמה זה 2+2?"
