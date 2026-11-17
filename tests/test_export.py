"""Attendance table and CSV/XLSX export columns."""
import csv
import io

from openpyxl import load_workbook

from conftest import make_id

COLUMNS = ["Student ID", "Name", "Check-in time", "Method", "Late", "Flags", "Signal dB"]


def test_live_table_columns(env):
    lesson = env.start()
    env.checkin(1)
    data = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/attendance", headers=env.lh).json()
    assert data["columns"] == COLUMNS
    row = data["rows"][0]
    assert row["Student ID"] == make_id(10000001) and row["Name"] == "סטודנט 1"
    assert row["Method"] == "sound" and row["Late"] == "no" and row["Flags"] == "" and row["Signal dB"] == 21.5


def test_csv_export(env):
    lesson = env.start()
    env.checkin(1, device="shared-device-1")
    env.checkin(2, device="shared-device-1")
    r = env.client.get(f"/api/lecturer/lessons/{lesson['id']}/attendance.csv", headers=env.lh)
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
    text = r.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == COLUMNS
    assert len(rows) == 3 and "shared device" in rows[1][5]
    # Israel time (UTC+2/+3) is used for the check-in time
    assert rows[1][2].startswith("2027-01-15")


def test_xlsx_one_sheet_per_lesson(env):
    first = env.start("שיעור ראשון")
    env.checkin(1)
    env.end(first["id"])
    env.clock.advance(7 * 24 * 3600)
    env.start("שיעור שני")
    env.checkin(1)
    env.checkin(2)
    r = env.client.get("/api/lecturer/attendance.xlsx", headers=env.lh)
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert len(wb.sheetnames) == 2
    assert "שיעור ראשון" in wb.sheetnames[0] and "שיעור שני" in wb.sheetnames[1]
    ws = wb[wb.sheetnames[1]]
    assert [c.value for c in ws[1]] == COLUMNS
    assert ws.max_row == 3


def test_export_requires_key(env):
    assert env.client.get("/api/lecturer/attendance.xlsx").status_code == 401


def test_import_csv_roster_updates_lesson_expected_and_exports_absent(env):
    lesson = env.start(expected=0)
    sid1 = make_id(10000001)
    sid2 = make_id(10000002)
    env.checkin(1)  # student 1 checks in before roster upload

    csv_text = f"ת״ז,שם מלא\n{sid1},סטודנט 1\n{sid2},סטודנט 2\n#,דנה ללא תז\n"
    r = env.client.post(
        f"/api/lecturer/lessons/{lesson['id']}/roster",
        headers=env.lh,
        files={"file": ("roster.csv", ("\ufeff" + csv_text).encode("utf-8"), "text/csv")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == 3 and body["expected_count"] == 3

    att = env.live()["attendance"]
    assert att["expected"] == 3 and att["missing"] == 2
    assert att["roster_total"] == 3 and att["roster_present"] == 1
    assert [m["name"] for m in att["roster_missing"]] == ["סטודנט 2", "דנה ללא תז"]

    # Checking in by name matches even without ID in roster
    env.checkin(99, name="דנה ללא תז")
    att2 = env.live()["attendance"]
    assert att2["roster_present"] == 2
    assert [m["name"] for m in att2["roster_missing"]] == ["סטודנט 2"]

    # Exported CSV and XLSX include checked-in rows + absent roster row
    csv_rows = list(csv.reader(io.StringIO(
        env.client.get(f"/api/lecturer/lessons/{lesson['id']}/attendance.csv", headers=env.lh).content.decode("utf-8-sig")
    )))
    assert len(csv_rows) == 4  # header + 2 checked-in + 1 absent
    assert csv_rows[-1][1] == "סטודנט 2" and csv_rows[-1][3] == "absent"

    wb = load_workbook(io.BytesIO(env.client.get("/api/lecturer/attendance.xlsx", headers=env.lh).content))
    ws = wb[wb.sheetnames[0]]
    assert ws.max_row == 4 and ws.cell(4, 2).value == "סטודנט 2" and ws.cell(4, 4).value == "absent"


def test_import_xlsx_roster_first_last_columns_validation_and_clear(env):
    from openpyxl import Workbook

    lesson = env.start(expected=5)
    sid1 = make_id(10000001)

    wb = Workbook()
    ws = wb.active
    ws.append(["Student ID", "First Name", "Last Name"])
    ws.append([sid1, "יוסי", "כהן"])
    ws.append(["", "רוני", "לוי"])
    buf = io.BytesIO()
    wb.save(buf)

    # Auth & invalid file validation
    assert env.client.post(f"/api/lecturer/lessons/{lesson['id']}/roster",
                           files={"file": ("r.xlsx", buf.getvalue(), "application/octet-stream")}).status_code == 401
    assert env.client.post(f"/api/lecturer/lessons/{lesson['id']}/roster", headers=env.lh,
                           files={"file": ("bad.pdf", b"%PDF-1.4\n", "application/pdf")}).status_code == 422

    r = env.client.post(
        f"/api/lecturer/lessons/{lesson['id']}/roster",
        headers=env.lh,
        files={"file": ("students.xlsx", buf.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r.status_code == 200
    assert [s["name"] for s in r.json()["students"]] == ["יוסי כהן", "רוני לוי"]
    assert env.live()["attendance"]["expected"] == 2

    # Clearing removes roster tracking cleanly
    assert env.client.delete(f"/api/lecturer/lessons/{lesson['id']}/roster", headers=env.lh).json()["cleared"] is True
    assert env.live()["attendance"]["roster_total"] == 0
