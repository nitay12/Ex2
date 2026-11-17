"""Homework: PDF/image submissions with OCR, explicit peer comparison + scores/ranks,
anonymisation, lecturer edit/hide, and release."""
import io

from PIL import Image, ImageDraw
from conftest import START, make_id
from tests_pdf import make_pdf

DAY = 24 * 3600


def _make_png(label: str = "HW") -> bytes:
    img = Image.new("RGB", (240, 80), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((10, 20), label, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf() -> bytes:
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=200, height=100)
    page.insert_image(fitz.Rect(10, 10, 190, 90), stream=_make_png("SCAN"))
    return doc.tobytes()


def _create(env, deadline=START + DAY, criteria="Base case\nComplexity analysis"):
    r = env.client.post("/api/lecturer/exercises", headers=env.lh,
                        data={"title": "תרגיל 1", "requirements": "Write a recursive function",
                              "criteria": criteria, "deadline": str(deadline),
                              "solution_text": "def f(n): return 1 if n == 0 else n * f(n-1)"},
                        files={"solution_file": ("sol.pdf", make_pdf("Official solution text"), "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()


def _submit(env, ex_id, n, text=None, receipt="", name=None, file_tuple=None):
    sid = make_id(20000000 + n)
    name = name or f"Student{n} Family{n}"
    body = text if text is not None else f"Submission of {name} ID {sid}: my recursive solution {n}"
    upload = file_tuple or ("hw.pdf", make_pdf(body), "application/pdf")
    return env.client.post(f"/api/exercises/{ex_id}/submission",
                           data={"student_id": sid, "name": name, "receipt": receipt},
                           files={"file": upload})


def test_create_exercise_and_list_for_students(env):
    ex = _create(env)
    assert ex["criteria"] == ["Base case", "Complexity analysis"]
    assert "Official solution text" in ex["solution_text"]
    public = env.client.get("/api/exercises").json()
    assert public[0]["title"] == "תרגיל 1" and public[0]["open"] is True
    assert "solution_text" not in public[0]


def test_exercise_needs_criteria(env):
    r = env.client.post("/api/lecturer/exercises", headers=env.lh,
                        data={"title": "x", "criteria": "", "deadline": str(START + DAY)})
    assert r.status_code == 422


def test_submit_replace_and_count(env):
    ex = _create(env)
    first = _submit(env, ex["id"], 1).json()
    assert first["replaced"] is False and first["receipt"]
    assert _submit(env, ex["id"], 1).status_code == 403
    again = _submit(env, ex["id"], 1, receipt=first["receipt"]).json()
    assert again["replaced"] is True
    _submit(env, ex["id"], 2)
    listing = env.client.get("/api/lecturer/exercises", headers=env.lh).json()
    assert listing[0]["submissions"] == 2


def test_submission_supports_pdf_images_and_scanned_pdf_via_ocr(env):
    ex = _create(env)
    # Invalid archive is rejected
    bad = env.client.post(f"/api/exercises/{ex['id']}/submission",
                          data={"student_id": make_id(20000001), "name": "Dana Cohen"},
                          files={"file": ("hw.docx", b"PK\x03\x04", "application/octet-stream")})
    assert bad.status_code == 422
    # Bad student ID rejected
    bad_id = env.client.post(f"/api/exercises/{ex['id']}/submission",
                             data={"student_id": "123", "name": "Dana Cohen"},
                             files={"file": ("hw.pdf", make_pdf("x"), "application/pdf")})
    assert bad_id.status_code == 422

    # Image submission goes through OCR cleanly
    img_res = _submit(env, ex["id"], 1, file_tuple=("scan.png", _make_png("def f(n):"), "image/png"))
    assert img_res.status_code == 200 and img_res.json()["text_chars"] > 0

    # Scanned PDF with no embedded text triggers PyMuPDF + OCR cleanly
    scan_res = _submit(env, ex["id"], 2, file_tuple=("scan.pdf", _make_scanned_pdf(), "application/pdf"))
    assert scan_res.status_code == 200 and scan_res.json()["text_chars"] > 0


def test_tesseract_ocr_fallback_without_heb_pack(monkeypatch):
    import sys
    import types
    from app.files import extract_assignment_text

    calls = []
    def fake_img_to_str(img, lang=None):
        calls.append(lang)
        if lang == "heb+eng":
            raise RuntimeError("Failed loading language 'heb'")
        return "Recognized homework answer"

    monkeypatch.setitem(sys.modules, "pytesseract", types.SimpleNamespace(image_to_string=fake_img_to_str))
    txt = extract_assignment_text(_make_png("ANS"), "image/png")
    assert calls == ["heb+eng", None] and txt == "Recognized homework answer"


def test_no_submission_after_deadline_and_no_review_before(env):
    ex = _create(env)
    _submit(env, ex["id"], 1)
    assert env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh).status_code == 409
    env.clock.advance(DAY)
    assert _submit(env, ex["id"], 2).status_code == 409


def test_review_is_anonymised_and_uses_solution_and_peers(env):
    ex = _create(env)
    for n in range(1, 6):
        _submit(env, ex["id"], n)
    env.clock.advance(DAY + 1)
    r = env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh)
    assert r.json()["review_status"] == "running"
    calls = [c for c in env.llm.calls if c[0] == "review_submission"]
    assert len(calls) == 5
    for _, (submission, peers) in calls:
        assert len(peers) == 4 and submission not in peers
        for n in range(1, 6):
            for secret in (make_id(20000000 + n), f"Student{n}", f"Family{n}"):
                assert secret not in submission and all(secret not in p for p in peers)
        assert "[הוסר]" in submission
    detail = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()
    assert detail["review_status"] == "done" and detail["submission_count"] == 5
    assert all(s["review"]["criteria"][0]["suggestion"] for s in detail["submissions"])
    assert env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh).status_code == 409


def test_explicit_peer_comparison_scores_and_ranks_replace_patterns(env):
    ex = _create(env)
    scores_by_sub = iter([95, 75, 85])

    def custom_review(criteria, submission, peers):
        sc = next(scores_by_sub)
        return {
            "score": sc,
            "summary": f"ציון {sc}",
            "peer_comparison_paragraph": f"הפתרון קיבל {sc} בהשוואה לפתרונות הכיתה.",
            "comparison_table": [
                {"aspect": "תנאי עצירה", "student_solution": "תקין",
                 "class_average": "חלקי", "best_solution": "מלא ונקי"}
            ],
            "criteria": [{"criterion": c, "status": "met", "comment": "טוב", "suggestion": "שמור על סגנון נקי"}
                         for c in criteria],
        }

    env.llm.review = custom_review
    r1 = _submit(env, ex["id"], 1).json()
    r2 = _submit(env, ex["id"], 2).json()
    r3 = _submit(env, ex["id"], 3).json()
    env.clock.advance(DAY + 1)
    env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh)

    detail = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()
    assert "patterns" not in detail
    assert detail["peer_stats"]["class_average"] == 85.0
    assert detail["peer_stats"]["highest_score"] == 95.0
    assert detail["peer_stats"]["total_reviewed"] == 3

    env.client.post(f"/api/lecturer/exercises/{ex['id']}/release", headers=env.lh, json={"released": True})
    m1 = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r1["receipt"]}).json()
    m2 = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r2["receipt"]}).json()
    m3 = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r3["receipt"]}).json()
    assert [m1["review"]["rank"], m2["review"]["rank"], m3["review"]["rank"]] == [1, 3, 2]
    assert m1["review"]["peer_comparison_paragraph"]
    assert m1["review"]["comparison_table"][0]["best_solution"] == "מלא ונקי"


def test_review_failure_can_be_retried(env):
    ex = _create(env)
    _submit(env, ex["id"], 1)
    env.llm.fail.add("review_submission")
    env.clock.advance(DAY + 1)
    env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh)
    assert env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()["review_status"] == "failed"
    env.llm.fail.clear()
    assert env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh).status_code == 200
    assert env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()["review_status"] == "done"


def test_edit_hide_and_release(env):
    ex = _create(env)
    r1 = _submit(env, ex["id"], 1).json()
    r2 = _submit(env, ex["id"], 2).json()
    env.clock.advance(DAY + 1)
    assert env.client.post(f"/api/lecturer/exercises/{ex['id']}/release", headers=env.lh,
                           json={"released": True}).status_code == 409
    env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh)
    subs = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()["submissions"]
    s1 = [s for s in subs if s["student_id"] == make_id(20000001)][0]
    s2 = [s for s in subs if s["student_id"] == make_id(20000002)][0]

    mine = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r1["receipt"]}).json()
    assert mine["released"] is False and mine["review"] is None and mine["peer_stats"] is None

    edited = dict(s1["review"])
    edited["score"] = 91
    edited["summary"] = "משוב ערוך"
    r = env.client.put(f"/api/lecturer/submissions/{s1['id']}/review", headers=env.lh, json={"review": edited})
    assert r.json()["edited"] is True
    env.client.put(f"/api/lecturer/submissions/{s2['id']}/review", headers=env.lh, json={"hidden": True})
    env.client.post(f"/api/lecturer/exercises/{ex['id']}/release", headers=env.lh, json={"released": True})

    mine = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r1["receipt"]}).json()
    assert mine["review"]["score"] == 91 and mine["review"]["summary"] == "משוב ערוך"
    assert mine["peer_stats"]["total_reviewed"] == 2
    hidden = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r2["receipt"]}).json()
    assert hidden["review"] is None and hidden["peer_stats"] is not None
    assert env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": "nope"}).status_code == 404


def test_lecturer_can_open_submission_file(env):
    ex = _create(env)
    _submit(env, ex["id"], 1)
    sid = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()["submissions"][0]["id"]
    r = env.client.get(f"/api/lecturer/submissions/{sid}/file", headers=env.lh)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
