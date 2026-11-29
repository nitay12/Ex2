"""Attendance: check-in by sound, windows, flags, late, Wi-Fi, band switch, closing."""
from conftest import make_id


def test_check_in_by_sound_issues_token_and_shows_on_dashboard(env):
    env.start(expected=48)
    res = env.checkin(1)
    assert res["status"] == "ok" and res["token"] and res["late"] is False
    assert "code" not in res
    att = env.live()["attendance"]
    assert att["count"] == 1 and att["expected"] == 48 and att["missing"] == 47
    assert att["by_sound"] == 1 and att["by_qr"] == 0 and att["flagged"] == 0


def test_invalid_student_id_is_rejected(env):
    env.start()
    r = env.client.post("/api/checkin", json={"student_id": "123456789", "name": "דנה כהן",
                                              "device_id": "device-0001", "method": "sound",
                                              "code": env.broadcast()["code"]})
    assert r.status_code == 422


def test_short_id_is_padded(env):
    env.start()
    sid = make_id(1234567)  # "012345674"-style id
    r = env.client.post("/api/checkin", json={"student_id": sid.lstrip("0"), "name": "דנה כהן",
                                              "device_id": "device-0001", "method": "sound",
                                              "code": env.broadcast()["code"]})
    assert r.json()["status"] == "ok"
    rows = env.client.get(f"/api/lecturer/lessons/{r.json()['lesson']['id']}/attendance", headers=env.lh).json()
    assert rows["rows"][0]["Student ID"] == sid


def test_wrong_code_is_not_accepted(env):
    env.start()
    code = env.broadcast()["code"]
    wrong = str((int(code) + 1) % 1_000_000).zfill(6)
    assert env.checkin(1, code=wrong)["status"] == "invalid_code"
    assert env.live()["attendance"]["count"] == 0


def test_no_lesson(env):
    assert env.checkin(1, code="123456")["status"] == "no_lesson"


def test_already_checked_in(env):
    env.start()
    env.checkin(1)
    again = env.checkin(1)
    assert again["status"] == "already" and "token" not in again
    assert env.live()["attendance"]["count"] == 1


def test_code_rotates_every_30_seconds(env):
    env.start()
    first = env.broadcast()
    assert first["rotates_in"] == 30
    env.clock.advance(30)
    assert env.broadcast()["code"] == first["next_code"]


def test_previous_window_code_accepted_within_grace_without_flag(env):
    env.start()
    old = env.broadcast()["code"]
    env.clock.advance(33)  # 3 s after rotation
    res = env.checkin(1, code=old)
    assert res["status"] == "ok"
    assert env.live()["attendance"]["flagged"] == 0


def test_previous_window_code_after_grace_is_flagged_not_rejected(env):
    env.start()
    old = env.broadcast()["code"]
    env.clock.advance(40)  # 10 s after rotation
    res = env.checkin(1, code=old)
    assert res["status"] == "ok" and res["token"]
    att = env.live()["attendance"]
    assert att["flagged"] == 1 and att["flags"][0]["reasons"] == ["late_code"]


def test_code_two_windows_old_is_rejected(env):
    env.start()
    old = env.broadcast()["code"]
    env.clock.advance(61)
    assert env.checkin(1, code=old)["status"] == "invalid_code"


def test_campus_wifi_suppresses_late_code_flag(env):
    env.start()
    old = env.broadcast()["code"]
    env.clock.advance(40)
    res = env.checkin(1, code=old, headers={"X-Forwarded-For": "10.20.3.4"})
    assert res["status"] == "ok"
    att = env.live()["attendance"]
    assert att["flagged"] == 0 and att["wifi_confirmed"] == 1


def test_off_campus_network_is_still_accepted(env):
    env.start()
    res = env.checkin(1, headers={"X-Forwarded-For": "84.1.2.3"})
    assert res["status"] == "ok"
    assert env.live()["attendance"]["wifi_confirmed"] == 0


def test_one_device_with_two_ids_flags_both(env):
    env.start()
    env.checkin(1, device="shared-phone-1")
    res = env.checkin(2, device="shared-phone-1")
    assert res["status"] == "ok"
    att = env.live()["attendance"]
    assert att["count"] == 2 and att["flagged"] == 2
    assert all("shared_device" in f["reasons"] for f in att["flags"])


def test_attendance_closes_after_15_minutes_and_reopens(env):
    lesson = env.start()
    env.clock.advance(15 * 60)
    assert env.broadcast()["active"] is False
    assert env.checkin(1, code="000000")["status"] == "closed"
    live_student = env.client.get("/api/student/live").json()
    assert live_student["lesson"]["attendance_open"] is False
    r = env.client.post(f"/api/lecturer/lessons/{lesson['id']}/attendance/reopen", headers=env.lh,
                        json={"minutes": 5})
    assert r.json()["attendance_open"] is True
    res = env.checkin(1)
    assert res["status"] == "ok" and res["late"] is True
    env.clock.advance(5 * 60)
    assert env.broadcast()["active"] is False


def test_late_after_10_minutes(env):
    env.start()
    env.checkin(1)
    env.clock.advance(11 * 60)
    assert env.checkin(2)["late"] is True
    lesson_id = env.live()["lesson"]["id"]
    rows = env.client.get(f"/api/lecturer/lessons/{lesson_id}/attendance", headers=env.lh).json()["rows"]
    assert [r["Late"] for r in rows] == ["no", "yes"]


def test_band_switches_when_over_40_percent_errors(env):
    env.start()
    for n in range(1, 4):
        env.checkin(n)
    for n in range(10, 13):
        r = env.client.post("/api/checkin/failure", json={"device_id": f"device-{n:04d}", "reason": "timeout"})
        assert r.status_code == 200
    # 3 failing devices / 6 attempts = 50% > 40%
    assert env.live()["lesson"]["band"] == "low"
    assert env.broadcast()["band"] == "low"
    assert env.client.get("/api/student/live").json()["lesson"]["band"] == "low"


def test_band_does_not_switch_at_or_below_40_percent(env):
    env.start()
    for n in range(1, 4):
        env.checkin(n)
    for n in range(10, 12):
        env.client.post("/api/checkin/failure", json={"device_id": f"device-{n:04d}", "reason": "timeout"})
    # 2 / 5 = 40% -> not over
    assert env.live()["lesson"]["band"] == "high"


def test_repeated_failures_from_one_phone_count_once(env):
    env.start()
    for n in range(1, 4):
        env.checkin(n)
    for _ in range(10):
        env.client.post("/api/checkin/failure", json={"device_id": "device-0099", "reason": "timeout"})
    assert env.live()["lesson"]["band"] == "high"


def test_flags_count_toward_band_switch(env):
    env.start()
    env.checkin(1)
    env.checkin(2)
    old = env.broadcast()["code"]
    env.clock.advance(40)
    for n in range(3, 6):
        env.checkin(n, code=old)  # flagged late_code
    assert env.live()["lesson"]["band"] == "low"


def test_lecturer_can_switch_band_manually(env):
    lesson = env.start()
    r = env.client.post(f"/api/lecturer/lessons/{lesson['id']}/band", headers=env.lh, json={"band": "low"})
    assert r.json()["band"] == "low"


def test_student_live_never_contains_the_code(env):
    env.start()
    code = env.broadcast()["code"]
    text = env.client.get("/api/student/live").text
    assert code not in text


def _tiny_png() -> bytes:
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (240, 240, 240)).save(buf, format="PNG")
    return buf.getvalue()


def test_photo_count_within_20_percent_matches_without_discrepancy(env):
    lesson = env.start()
    for n in range(1, 6):
        env.checkin(n)
    env.detector.count = 6  # |5 - 6| / 6 = 16.7% <= 20%
    r = env.client.post(
        f"/api/lecturer/lessons/{lesson['id']}/attendance/photo-count",
        headers=env.lh,
        files={"file": ("classroom.png", _tiny_png(), "image/png")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["people_count"] == 6 and body["checked_in"] == 5 and body["discrepancy"] is False
    live_att = env.live()["attendance"]
    assert live_att["photo_check"]["discrepancy"] is False and live_att["photo_check"]["people_count"] == 6


def test_photo_count_over_20_percent_triggers_discrepancy_warning(env):
    lesson = env.start()
    for n in range(1, 11):
        env.checkin(n)
    env.detector.count = 6  # |10 - 6| / 10 = 40% > 20%
    # Auth & image validation
    assert env.client.post(
        f"/api/lecturer/lessons/{lesson['id']}/attendance/photo-count",
        files={"file": ("classroom.png", _tiny_png(), "image/png")},
    ).status_code == 401
    assert env.client.post(
        f"/api/lecturer/lessons/{lesson['id']}/attendance/photo-count",
        headers=env.lh,
        files={"file": ("bad.pdf", b"%PDF-1.4\n", "application/pdf")},
    ).status_code == 422

    r = env.client.post(
        f"/api/lecturer/lessons/{lesson['id']}/attendance/photo-count",
        headers=env.lh,
        files={"file": ("classroom.png", _tiny_png(), "image/png")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["discrepancy"] is True
    assert body["diff_pct"] == 0.4
    assert "Discrepancy detected: 10 check-ins vs 6 people detected" in body["message"]
    assert env.live()["attendance"]["photo_check"]["discrepancy"] is True


def test_yolo_person_detector_uses_class_0_no_facial_recognition(monkeypatch):
    import sys
    import types
    from app.vision import YOLOPersonDetector

    seen = {}

    class _Boxes:
        def __init__(self, n):
            self._n = n
            self.conf = [0.9] * n
        def __len__(self):
            return self._n

    class _FakeYOLO:
        def __init__(self, weights):
            seen["weights"] = weights
        def predict(self, img, classes=None, conf=None, verbose=None):
            seen["classes"] = classes
            seen["shape"] = getattr(img, "shape", None)
            return [types.SimpleNamespace(boxes=_Boxes(3))]

    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=_FakeYOLO))
    det = YOLOPersonDetector(weights="yolov8n.pt")
    res = det.count_people(_tiny_png())
    assert seen["weights"] == "yolov8n.pt"
    assert seen["classes"] == [0]  # generic person detection ONLY
    assert res["count"] == 3 and res["confidence_avg"] == 0.9


def test_yolo_annotated_green_boxes_preview(monkeypatch):
    import sys
    import types
    from app.vision import YOLOPersonDetector

    class _BoxesWithXYXY:
        def __init__(self):
            self.conf = [0.88, 0.76]
            self.xyxy = [[5.0, 8.0, 28.0, 55.0], [32.0, 10.0, 58.0, 56.0]]
        def __len__(self):
            return 2

    class _FakeYOLO:
        def __init__(self, weights):
            pass
        def predict(self, img, classes=None, imgsz=None, conf=None, iou=None, verbose=None):
            return [types.SimpleNamespace(boxes=_BoxesWithXYXY())]

    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=_FakeYOLO))
    det = YOLOPersonDetector()
    res = det.count_people(_tiny_png())
    assert res["count"] == 2
    assert isinstance(res["annotated_image"], str)
    assert res["annotated_image"].startswith("data:image/jpeg;base64,")


def test_yolo_never_upscales_small_photos():
    """Upscaling a small photo to 1920 px made YOLO box the same person twice."""
    import types
    from app.vision import YOLOPersonDetector

    det = YOLOPersonDetector()
    shape = lambda h, w: types.SimpleNamespace(shape=(h, w, 3))
    assert det._imgsz_for(shape(1080, 810)) == 1088      # phone photo: its own size
    assert det._imgsz_for(shape(3000, 4000)) == 1920     # big hall photo: capped at 1920
    assert det._imgsz_for(shape(100, 120)) == 320        # tiny image: minimum size
