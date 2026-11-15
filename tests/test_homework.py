"""Homework: exercises, submissions, anonymised review, patterns, edit/hide, release."""
from conftest import START, make_id
from tests_pdf import make_pdf

DAY = 24 * 3600


def _create(env, deadline=START + DAY, criteria="Base case\nComplexity analysis"):
    r = env.client.post("/api/lecturer/exercises", headers=env.lh,
                        data={"title": "תרגיל 1", "requirements": "Write a recursive function",
                              "criteria": criteria, "deadline": str(deadline),
                              "solution_text": "def f(n): return 1 if n == 0 else n * f(n-1)"},
                        files={"solution_file": ("sol.pdf", make_pdf("Official solution text"), "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()


def _submit(env, ex_id, n, text=None, receipt="", name=None):
    sid = make_id(20000000 + n)
    name = name or f"Student{n} Family{n}"
    body = text if text is not None else f"Submission of {name} ID {sid}: my recursive solution {n}"
    return env.client.post(f"/api/exercises/{ex_id}/submission",
                           data={"student_id": sid, "name": name, "receipt": receipt},
                           files={"file": ("hw.pdf", make_pdf(body), "application/pdf")})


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
    # someone else with the same ID but without the receipt cannot overwrite
    assert _submit(env, ex["id"], 1).status_code == 403
    again = _submit(env, ex["id"], 1, receipt=first["receipt"]).json()
    assert again["replaced"] is True
    _submit(env, ex["id"], 2)
    listing = env.client.get("/api/lecturer/exercises", headers=env.lh).json()
    assert listing[0]["submissions"] == 2


def test_submission_must_be_pdf_and_valid_id(env):
    ex = _create(env)
    r = env.client.post(f"/api/exercises/{ex['id']}/submission",
                        data={"student_id": make_id(20000001), "name": "Dana Cohen"},
                        files={"file": ("hw.docx", b"PK\x03\x04", "application/octet-stream")})
    assert r.status_code == 422
    r = env.client.post(f"/api/exercises/{ex['id']}/submission",
                        data={"student_id": "123", "name": "Dana Cohen"},
                        files={"file": ("hw.pdf", make_pdf("x"), "application/pdf")})
    assert r.status_code == 422


def test_no_submission_after_deadline_and_no_review_before(env):
    ex = _create(env)
    _submit(env, ex["id"], 1)
    assert env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh).status_code == 409
    env.clock.advance(DAY)
    assert _submit(env, ex["id"], 2).status_code == 409


def test_review_is_anonymised_and_uses_solution_and_three_peers(env):
    ex = _create(env)
    for n in range(1, 6):
        _submit(env, ex["id"], n)
    env.clock.advance(DAY + 1)
    r = env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh)
    assert r.json()["review_status"] == "running"
    calls = [c for c in env.llm.calls if c[0] == "review_submission"]
    assert len(calls) == 5
    for _, (submission, peers) in calls:
        assert len(peers) == 3 and submission not in peers
        for n in range(1, 6):
            for secret in (make_id(20000000 + n), f"Student{n}", f"Family{n}"):
                assert secret not in submission and all(secret not in p for p in peers)
        assert "[הוסר]" in submission
    detail = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()
    assert detail["review_status"] == "done" and detail["submission_count"] == 5
    assert all(s["review"]["criteria"][0]["suggestion"] for s in detail["submissions"])
    # running the review is one-time
    assert env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh).status_code == 409


def test_class_patterns_per_criterion(env):
    ex = _create(env)
    for n in range(1, 5):
        _submit(env, ex["id"], n)
    env.clock.advance(DAY + 1)
    env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh)
    patterns = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()["patterns"]
    base = [p for p in patterns if p["criterion"] == "Base case"][0]
    assert base["missing"] == 4 and base["total"] == 4
    assert base["headline"].startswith("4 מתוך 4")
    assert base["pattern"] == "דפוס: Base case"


def test_patterns_fall_back_to_counts_when_llm_fails(env):
    ex = _create(env)
    for n in range(1, 3):
        _submit(env, ex["id"], n)
    env.llm.fail.add("class_patterns")
    env.clock.advance(DAY + 1)
    env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh)
    detail = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()
    assert detail["review_status"] == "done"
    assert detail["patterns"][0]["headline"] and detail["patterns"][0]["pattern"] == ""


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
                           json={"released": True}).status_code == 409  # review first
    env.client.post(f"/api/lecturer/exercises/{ex['id']}/review", headers=env.lh)
    subs = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()["submissions"]
    s1 = [s for s in subs if s["student_id"] == make_id(20000001)][0]
    s2 = [s for s in subs if s["student_id"] == make_id(20000002)][0]

    # before release, students see nothing
    mine = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r1["receipt"]}).json()
    assert mine["released"] is False and mine["review"] is None and mine["patterns"] is None

    edited = dict(s1["review"])
    edited["summary"] = "משוב ערוך"
    r = env.client.put(f"/api/lecturer/submissions/{s1['id']}/review", headers=env.lh, json={"review": edited})
    assert r.json()["edited"] is True
    env.client.put(f"/api/lecturer/submissions/{s2['id']}/review", headers=env.lh, json={"hidden": True})
    env.client.post(f"/api/lecturer/exercises/{ex['id']}/release", headers=env.lh, json={"released": True})

    mine = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r1["receipt"]}).json()
    assert mine["advisory"] is True and mine["review"]["summary"] == "משוב ערוך"
    assert all(c["suggestion"] for c in mine["review"]["criteria"])
    assert mine["patterns"][0]["headline"]
    text = str(mine)
    for forbidden in ("rank", "score", "grade", "percentile"):
        assert forbidden not in text
    hidden = env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": r2["receipt"]}).json()
    assert hidden["review"] is None and hidden["patterns"]  # patterns still shown
    assert env.client.get(f"/api/exercises/{ex['id']}/mine", params={"receipt": "nope"}).status_code == 404


def test_lecturer_can_open_submission_pdf(env):
    ex = _create(env)
    _submit(env, ex["id"], 1)
    sid = env.client.get(f"/api/lecturer/exercises/{ex['id']}", headers=env.lh).json()["submissions"][0]["id"]
    r = env.client.get(f"/api/lecturer/submissions/{sid}/file", headers=env.lh)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
