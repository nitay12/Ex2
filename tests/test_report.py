"""Lesson report flow: uploads, background processing, timeline, drafts, focused summaries."""
from conftest import START


def _pdf(text: str) -> bytes:
    from tests_pdf import make_pdf
    return make_pdf(text)


def _run_lesson(env, topics=None, minutes=20):
    lesson = env.start(topics=topics or [])
    tokens = [env.token(n) for n in range(1, 11)]
    return lesson, tokens


def _upload_recording(env, lesson_id, started_at=START - 60):
    return env.client.post(f"/api/lecturer/lessons/{lesson_id}/recording", headers=env.lh,
                           data={"recording_started_at": str(started_at)},
                           files={"file": ("lesson.mp3", b"ID3fakeaudio", "audio/mpeg")})


def test_recording_requires_ended_lesson_and_media_file(env):
    lesson = env.start()
    assert _upload_recording(env, lesson["id"]).status_code == 409
    env.end(lesson["id"])
    r = env.client.post(f"/api/lecturer/lessons/{lesson['id']}/recording", headers=env.lh,
                        data={"recording_started_at": str(START)},
                        files={"file": ("x.txt", b"hello", "text/plain")})
    assert r.status_code == 422


def test_full_report(env):
    lesson, tokens = _run_lesson(env, topics=["מבוא", "רקורסיה"])
    lid = lesson["id"]
    # minute 2: 4 of 10 students confused -> a peak
    env.clock.advance(2 * 60)
    for t in tokens[:4]:
        env.client.post("/api/reactions", headers=t, json={"kind": "confused"})
    env.clock.advance(3 * 60)
    env.client.post(f"/api/lecturer/lessons/{lid}/next-topic", headers=env.lh)
    topics = env.client.get("/api/student/live", headers=tokens[0]).json()["topics"]
    recursion = [t for t in topics if t["name"] == "רקורסיה"][0]["id"]
    for t in tokens[:4]:
        env.client.post(f"/api/topics/{recursion}/confused", headers=t, json={"confused": True})
    q_open = env.client.post("/api/questions", headers=tokens[0], json={"text": "מה תנאי העצירה?"}).json()["id"]
    q_done = env.client.post("/api/questions", headers=tokens[1], json={"text": "נענתה בכיתה"}).json()["id"]
    env.client.post(f"/api/lecturer/questions/{q_done}/answered", headers=env.lh, json={"answered": True})
    pid = env.client.post(f"/api/lecturer/lessons/{lid}/polls", headers=env.lh, json={"question": "Q1"}).json()["current_id"]
    env.client.post(f"/api/polls/{pid}/answer", headers=tokens[0], json={"choice": "A"})
    env.client.post(f"/api/lessons/{lid}/comments", headers=tokens[2], json={"text": "שיעור מעולה"})
    env.clock.advance(5 * 60)
    env.end(lid)

    slides = env.client.post(f"/api/lecturer/lessons/{lid}/slides", headers=env.lh,
                             files={"file": ("slides.pdf", _pdf("Recursion base case slide"), "application/pdf")})
    assert slides.status_code == 200 and slides.json()["text_chars"] > 0
    r = _upload_recording(env, lid)
    assert r.json()["report_status"] == "processing"

    rep = env.client.get(f"/api/lecturer/lessons/{lid}/report", headers=env.lh).json()
    assert rep["status"] == "done", rep["error"]
    assert rep["summary"] == "סיכום השיעור"
    assert rep["has_recording"] and rep["has_slides"] and rep["has_transcript"]
    # timeline with peak linked to recording time (recording started 60 s before the lesson)
    peaks = rep["peaks"]
    assert len(peaks) == 1 and peaks[0]["minute"] == 2
    assert peaks[0]["offset"] == 60 + 120 and peaks[0]["confused_pct"] == 0.4
    assert all("topic_id" in p for p in rep["timeline"])
    assert [t["name"] for t in rep["topics"]] == ["מבוא", "רקורסיה"]
    assert rep["topics"][0]["offset"] == 60
    # drafts only for questions not answered in class
    by_id = {q["id"]: q for q in rep["questions"]}
    assert by_id[q_open]["status"] == "draft" and by_id[q_open]["draft"].startswith("טיוטה")
    assert by_id[q_done]["status"] == "open" and by_id[q_done]["draft"] is None
    draft_call = [c for c in env.llm.calls if c[0] == "draft_answer"][0]
    assert "Recursion base case" in draft_call[1][2]  # slides were used
    # focused summary for the topic over 30%
    rec_topic = [t for t in rep["topics"] if t["name"] == "רקורסיה"][0]
    assert rec_topic["over_threshold"] and rec_topic["summary"] == "סיכום ממוקד: רקורסיה"
    assert [t for t in rep["topics"] if t["name"] == "מבוא"][0]["summary"] is None
    # polls and comments in the report
    assert rep["polls"][0]["rounds"][0]["counts"]["A"]["count"] == 1
    assert rep["comments"][0]["text"] == "שיעור מעולה"
    # recording is served for "open at this moment"
    assert env.client.get(f"/api/lecturer/lessons/{lid}/recording", headers=env.lh).status_code == 200


def test_draft_review_and_student_lesson_page(env):
    lesson, tokens = _run_lesson(env)
    lid = lesson["id"]
    q1 = env.client.post("/api/questions", headers=tokens[0], json={"text": "שאלה 1"}).json()["id"]
    q2 = env.client.post("/api/questions", headers=tokens[0], json={"text": "שאלה 2"}).json()["id"]
    q3 = env.client.post("/api/questions", headers=tokens[0], json={"text": "שאלה 3"}).json()["id"]
    q4 = env.client.post("/api/questions", headers=tokens[0], json={"text": "שאלה 4"}).json()["id"]
    env.end(lid)
    _upload_recording(env, lid)
    page = env.client.get(f"/api/student/lessons/{lid}").json()
    assert page["answers"] == []  # nothing reaches students before approval
    env.client.post(f"/api/lecturer/questions/{q1}/review", headers=env.lh, json={"action": "approve"})
    env.client.post(f"/api/lecturer/questions/{q2}/review", headers=env.lh,
                    json={"action": "approve", "answer": "תשובה ערוכה"})
    env.client.post(f"/api/lecturer/questions/{q3}/review", headers=env.lh, json={"action": "reject"})
    env.client.post(f"/api/lecturer/questions/{q4}/review", headers=env.lh, json={"action": "next_lesson"})
    page = env.client.get(f"/api/student/lessons/{lid}").json()
    assert page["answers"] == [{"question": "שאלה 1", "answer": "טיוטה: שאלה 1"},
                               {"question": "שאלה 2", "answer": "תשובה ערוכה"}]
    assert page["next_lesson_count"] == 1
    statuses = {q["id"]: q["status"] for q in
                env.client.get(f"/api/lecturer/lessons/{lid}/report", headers=env.lh).json()["questions"]}
    assert statuses == {q1: "approved", q2: "approved", q3: "rejected", q4: "next_lesson"}


def test_focused_summary_published_to_students(env):
    lesson, tokens = _run_lesson(env)
    tid = env.client.get("/api/student/live", headers=tokens[0]).json()["topics"][0]["id"]
    for t in tokens[:5]:
        env.client.post(f"/api/topics/{tid}/confused", headers=t, json={"confused": True})
    env.end(lesson["id"])
    _upload_recording(env, lesson["id"])
    assert env.client.get(f"/api/student/lessons/{lesson['id']}").json()["summaries"] == []
    r = env.client.post(f"/api/lecturer/topics/{tid}/summary", headers=env.lh, json={"published": True})
    assert r.status_code == 200
    summaries = env.client.get(f"/api/student/lessons/{lesson['id']}").json()["summaries"]
    assert summaries == [{"topic": "נושא 1", "summary": "סיכום ממוקד: נושא 1"}]


def test_topic_boundaries_suggested_when_next_topic_never_pressed(env):
    lesson, _ = _run_lesson(env)
    env.clock.advance(20 * 60)
    env.end(lesson["id"])
    _upload_recording(env, lesson["id"], started_at=START)
    rep = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/report", headers=env.lh).json()
    assert rep["topics_suggested"] is True
    assert [(t["name"], t["offset"], t["suggested"]) for t in rep["topics"]] == \
           [("מבוא", 0, True), ("רקורסיה", 600, True)]
    assert rep["timeline"][12]["topic_id"] == rep["topics"][1]["id"]


def test_no_suggestion_when_lecturer_marked_topics(env):
    lesson = env.start(topics=["א", "ב"])
    env.end(lesson["id"])
    _upload_recording(env, lesson["id"])
    rep = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/report", headers=env.lh).json()
    assert rep["topics_suggested"] is False
    assert not any(c[0] == "suggest_topics" for c in env.llm.calls)


def test_transcription_failure_still_gives_partial_report(env):
    lesson, tokens = _run_lesson(env)
    env.client.post("/api/questions", headers=tokens[0], json={"text": "שאלה"})
    env.client.post("/api/reactions", headers=tokens[0], json={"kind": "example"})
    env.end(lesson["id"])
    env.stt.fail = True
    _upload_recording(env, lesson["id"])
    rep = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/report", headers=env.lh).json()
    assert rep["status"] == "partial" and "transcription" in rep["error"]
    assert rep["summary"] is None and rep["timeline"][0]["example_pct"] == 0.1
    assert rep["questions"][0]["status"] == "open"  # no transcript and no slides -> no draft


def test_llm_failure_keeps_questions_and_can_be_reprocessed(env):
    lesson, tokens = _run_lesson(env)
    env.client.post("/api/questions", headers=tokens[0], json={"text": "שאלה"})
    env.end(lesson["id"])
    env.llm.fail.add("all")
    _upload_recording(env, lesson["id"])
    rep = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/report", headers=env.lh).json()
    assert rep["status"] == "partial" and rep["questions"][0]["status"] == "open"
    env.llm.fail.clear()
    env.client.post(f"/api/lecturer/lessons/{lesson['id']}/report/process", headers=env.lh)
    rep = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/report", headers=env.lh).json()
    assert rep["status"] == "done" and rep["questions"][0]["status"] == "draft"


def test_ffmpeg_under_25mb_does_not_chunk(tmp_path, monkeypatch):
    import sys
    import types
    from app.media import FFmpegMediaProcessor, WHISPER_MAX_BYTES

    src = tmp_path / "lecture.mp4"
    src.write_bytes(b"fake-video")
    calls = {"probe": 0, "runs": []}

    class _Stream:
        def __init__(self, out_path=None):
            self.out_path = out_path
        def output(self, out_path, **kwargs):
            self.kwargs = kwargs
            return _StreamWithOut(out_path, kwargs)

    class _StreamWithOut:
        def __init__(self, out_path, kwargs):
            self.out_path = out_path
            self.kwargs = kwargs
        def overwrite_output(self):
            return self
        def run(self, **run_kwargs):
            calls["runs"].append((self.out_path, self.kwargs))
            with open(self.out_path, "wb") as fh:
                fh.write(b"\x00" * (10 * 1024 * 1024))  # 10 MB <= 25 MB

    fake_mod = types.SimpleNamespace(
        input=lambda p: _Stream(),
        probe=lambda p: calls.__setitem__("probe", calls["probe"] + 1) or {"format": {"duration": "120.0"}},
    )
    monkeypatch.setitem(sys.modules, "ffmpeg", fake_mod)

    transcribe_calls = []
    proc = FFmpegMediaProcessor(threshold_bytes=WHISPER_MAX_BYTES)
    res = proc.transcribe_recording(src, lambda p: transcribe_calls.append(p) or {
        "text": "תמלול קצר",
        "segments": [{"start": 0.0, "end": 4.0, "text": "תמלול קצר"}],
    })
    assert len(calls["runs"]) == 1
    assert calls["runs"][0][1]["vn"] is None and calls["runs"][0][1]["acodec"] == "libmp3lame"
    assert calls["probe"] == 0  # MUST NOT chunk when <= 25 MB
    assert len(transcribe_calls) == 1
    assert res["text"] == "תמלול קצר"


def test_ffmpeg_over_25mb_splits_chunks_and_unifies(tmp_path, monkeypatch):
    import sys
    import types
    from app.media import FFmpegMediaProcessor

    src = tmp_path / "long_zoom.mp4"
    src.write_bytes(b"fake-long-video")
    calls = {"runs": []}

    class _Stream:
        def output(self, out_path, **kwargs):
            return _StreamOut(out_path, kwargs)

    class _StreamOut:
        def __init__(self, out_path, kwargs):
            self.out_path = out_path
            self.kwargs = kwargs
        def overwrite_output(self):
            return self
        def run(self, **_kw):
            calls["runs"].append((self.out_path, self.kwargs))
            size = 26 * 1024 * 1024 if self.out_path.endswith("audio.mp3") else 13 * 1024 * 1024
            with open(self.out_path, "wb") as fh:
                fh.write(b"\x00" * size)

    fake_mod = types.SimpleNamespace(
        input=lambda p: _Stream(),
        probe=lambda p: {"format": {"duration": "200.0"}},
    )
    monkeypatch.setitem(sys.modules, "ffmpeg", fake_mod)

    seen = []
    def fake_transcribe(chunk_path):
        idx = len(seen)
        seen.append(chunk_path.name)
        return {
            "text": f"חלק {idx + 1}",
            "segments": [{"start": 1.0, "end": 5.0, "text": f"קטע {idx + 1}"}],
        }

    proc = FFmpegMediaProcessor(threshold_bytes=25 * 1024 * 1024, chunk_target_bytes=20 * 1024 * 1024)
    res = proc.transcribe_recording(src, fake_transcribe)
    assert len(seen) == 2
    assert res["text"] == "חלק 1 חלק 2"
    assert [s["start"] for s in res["segments"]] == [1.0, 101.0]
    assert [s["text"] for s in res["segments"]] == ["קטע 1", "קטע 2"]


def test_upload_video_triggers_background_media_pipeline(tmp_path):
    from conftest import KEY, START, FakeLLM, FakeTranscriber
    from fastapi.testclient import TestClient
    from app.clock import FakeClock
    from app.config import Settings
    from app.main import create_app

    called = []
    class _SpyMedia:
        def transcribe_recording(self, src_path, transcribe_fn):
            called.append(src_path.name)
            return transcribe_fn(src_path)

    app = create_app(
        Settings(data_dir=tmp_path, lecturer_key=KEY),
        clock=FakeClock(START), llm=FakeLLM(), transcriber=FakeTranscriber(), media=_SpyMedia(),
    )
    c = TestClient(app)
    lh = {"X-Lecturer-Key": KEY}
    lid = c.post("/api/lecturer/lessons", headers=lh, json={"title": "Zoom"}).json()["id"]
    c.post(f"/api/lecturer/lessons/{lid}/end", headers=lh)
    r = c.post(
        f"/api/lecturer/lessons/{lid}/recording",
        headers=lh,
        data={"recording_started_at": str(START)},
        files={"file": ("zoom.mp4", b"\x00\x00\x00\x20ftypmp42", "video/mp4")},
    )
    assert r.status_code == 200
    rep = c.get(f"/api/lecturer/lessons/{lid}/report", headers=lh).json()
    assert rep["status"] == "done" and called == ["recording.mp4"]
    c.close()
    app.state.ctx.db.close()
