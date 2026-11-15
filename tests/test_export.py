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
