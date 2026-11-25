"""Test seam: the FastAPI app through its HTTP API only.

Each test gets a fresh SQLite database, a fake clock it can move, and fake
LLM / transcription adapters that return set answers or fail on demand.
"""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

from app.adapters.llm import AdapterError
from app.clock import FakeClock
from app.config import Settings
from app.main import create_app
from app.media import PassthroughMediaProcessor

KEY = "test-lecturer-key"
START = 1_800_000_000.0  # divisible by 30 and by 60


class FakeLLM:
    def __init__(self):
        self.fail: set[str] = set()
        self.calls: list[tuple] = []
        self.clarification: str | None = "האם התכוונת לרקורסיה? זה בשקף הקודם."
        self.groups = None  # None -> one group with every id
        self.topics = [{"name": "מבוא", "start": 0}, {"name": "רקורסיה", "start": 600}]
        self.review = None

    def _call(self, name, *args):
        self.calls.append((name, args))
        if name in self.fail or "all" in self.fail:
            raise AdapterError(f"{name} failed")

    def clarify(self, question, topic, context):
        self._call("clarify", question)
        return self.clarification

    def group_questions(self, questions):
        self._call("group_questions", questions)
        if self.groups is not None:
            return self.groups
        return [{"label": "נושא כללי", "ids": [q["id"] for q in questions]}]

    def summarize(self, transcript, topics):
        self._call("summarize", transcript)
        return "סיכום השיעור"

    def summarize_slides(self, slides, topics):
        self._call("summarize_slides", slides)
        return "סיכום המצגת"

    def suggest_topics(self, segments):
        self._call("suggest_topics", segments)
        return self.topics

    def draft_answer(self, question, transcript, slides):
        self._call("draft_answer", question, transcript, slides)
        return f"טיוטה: {question}"

    def topic_summary(self, topic, transcript, slides):
        self._call("topic_summary", topic)
        return f"סיכום ממוקד: {topic}"

    def review_submission(self, requirements, criteria, solution, submission, peers):
        self._call("review_submission", submission, peers)
        if self.review:
            return self.review(criteria, submission, peers)
        return {
            "score": 82,
            "summary": "עבודה טובה",
            "peer_comparison_paragraph": "הפתרון שלך דומה לממוצע הכיתתי אך חסר טיפול במקרה הקצה לעומת הפתרונות המובילים.",
            "comparison_table": [
                {"aspect": c, "student_solution": "מיושם חלקית",
                 "class_average": "מיושם חלקית", "best_solution": "מלא וברור"}
                for c in criteria
            ],
            "criteria": [
                {"criterion": c, "status": "missing" if i == 0 else "met",
                 "comment": "הערה", "suggestion": "הצעה לשיפור"}
                for i, c in enumerate(criteria)
            ],
        }


class FakeTranscriber:
    def __init__(self):
        self.fail = False
        self.result = {"text": "שלום לכולם. היום נדבר על רקורסיה.",
                       "segments": [{"start": 0, "end": 5, "text": "שלום לכולם."},
                                    {"start": 600, "end": 610, "text": "היום נדבר על רקורסיה."}]}

    def transcribe(self, path):
        if self.fail:
            raise AdapterError("transcription failed")
        return self.result


class FakeDetector:
    def __init__(self, count: int = 10):
        self.count = count
        self.calls = 0

    def count_people(self, image_bytes: bytes) -> dict:
        self.calls += 1
        return {
            "count": self.count,
            "confidence_avg": 0.91,
            "model": "yolov8n.pt",
            "annotated_image": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/",
        }


def make_id(base: int) -> str:
    """A valid Israeli ID built from an 8-digit base (test data helper)."""
    digits = str(base).zfill(8)
    total = 0
    for i, ch in enumerate(digits):
        d = int(ch) * (1 if i % 2 == 0 else 2)
        total += d - 9 if d > 9 else d
    return digits + str((10 - total % 10) % 10)


@dataclass
class Env:
    client: TestClient
    clock: FakeClock
    llm: FakeLLM
    stt: FakeTranscriber
    app: object
    detector: FakeDetector
    devices: int = field(default=0)

    @property
    def lh(self) -> dict:
        return {"X-Lecturer-Key": KEY}

    # ----- lecturer helpers
    def start(self, title="שיעור 1", expected=10, topics=None, duration=90) -> dict:
        r = self.client.post("/api/lecturer/lessons", headers=self.lh,
                             json={"title": title, "expected_count": expected,
                                   "topics": topics or [], "duration_min": duration})
        assert r.status_code == 200, r.text
        return r.json()

    def broadcast(self) -> dict:
        return self.client.get("/api/lecturer/broadcast", headers=self.lh).json()

    def live(self) -> dict:
        return self.client.get("/api/lecturer/live", headers=self.lh).json()

    def end(self, lesson_id: int) -> dict:
        return self.client.post(f"/api/lecturer/lessons/{lesson_id}/end", headers=self.lh).json()

    # ----- student helpers
    def checkin(self, n: int, code: str | None = None, device: str | None = None, **extra) -> dict:
        headers = extra.pop("headers", None) or {}
        body = {"student_id": make_id(10000000 + n), "name": f"סטודנט {n}",
                "device_id": device or f"device-{n:04d}", "method": "sound",
                "code": code if code is not None else self.broadcast()["code"], "signal_db": 21.5}
        body.update(extra)
        r = self.client.post("/api/checkin", json=body, headers=headers)
        assert r.status_code == 200, r.text
        return r.json()

    def token(self, n: int) -> dict:
        res = self.checkin(n)
        assert res["status"] == "ok", res
        return {"X-Lesson-Token": res["token"]}


@pytest.fixture
def env(tmp_path):
    clock = FakeClock(START)
    llm = FakeLLM()
    stt = FakeTranscriber()
    settings = Settings(data_dir=tmp_path, lecturer_key=KEY, public_base_url="https://nochach.test",
                        campus_networks=[ipaddress.ip_network("10.20.0.0/16")], trust_proxy=True)
    app = create_app(
        settings, clock=clock, llm=llm, transcriber=stt,
        media=PassthroughMediaProcessor(),
        ocr=lambda img: "OCR extracted assignment solution",
        detector=(detector := FakeDetector()),
    )
    client = TestClient(app)
    yield Env(client=client, clock=clock, llm=llm, stt=stt, app=app, detector=detector)
    client.close()
    app.state.ctx.db.close()
