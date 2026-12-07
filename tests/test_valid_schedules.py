"""Positive tests: valid sample data must produce correct schedules."""
import json
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("ortools")

from modules import run
from storage import Store
from validation import ids

SAMPLE = json.loads((Path(__file__).resolve().parents[1] / "data/sample_data.json").read_text())


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "valid.db")


def publish(store, module, draft_id):
    with store.connect() as c:
        c.execute("UPDATE drafts SET status='Published' WHERE id=?", (draft_id,))
        c.execute("INSERT OR REPLACE INTO finals(module, draft_id) VALUES (?, ?)", (module, draft_id))


def test_timetable_has_no_clashes(store):
    result = run("timetable", store, SAMPLE)
    assert "draft_id" in result, result
    rows = store.get(result["draft_id"])["payload"]["timetable_long"]
    assert rows

    sections = Counter((r["section_id"], r["day"], r["period"]) for r in rows)
    assert max(sections.values()) == 1, "a section has two classes at once"

    teachers = Counter((f, r["day"], r["period"]) for r in rows for f in ids(r["faculty_ids"]))
    assert max(teachers.values()) == 1, "a teacher is double-booked"

    rooms = Counter((r["room"], r["day"], r["period"]) for r in rows if r["room"])
    assert not rooms or max(rooms.values()) == 1, "a room is double-booked"


def test_every_registration_seated_once(store):
    result = run("seating", store, SAMPLE)
    assert "draft_id" in result, result
    seats = store.get(result["draft_id"])["payload"]["seat_rows"]

    registrations = Counter((str(r["session_id"]), str(r["roll_no"])) for r in SAMPLE["Exam_Students"])
    seated = Counter((r["session_id"], r["roll_no"]) for r in seats)
    assert seated == registrations

    places = Counter((r["session_id"], r["room_id"], r["seat"]) for r in seats)
    assert max(places.values()) == 1, "two students share a seat"


def test_roster_skips_leave_and_covers_rooms(store):
    seating = run("seating", store, SAMPLE)
    publish(store, "seating", seating["draft_id"])

    result = run("roster", store, SAMPLE)
    assert "draft_id" in result, result
    roster = store.get(result["draft_id"])["payload"]["roster_rows"]

    sessions = {s["session_id"]: s for s in SAMPLE["Exam_Sessions"]}
    for lv in SAMPLE["Leave"]:
        slots = {"FN", "AN"} if str(lv.get("slot") or "").upper() in ("", "BOTH", "FULL", "FULL DAY") else {lv["slot"].upper()}
        for r in roster:
            ses = sessions[r["session_id"]]
            on_leave = lv["from_date"] <= ses["date"] <= lv["to_date"] and ses["slot"].upper() in slots
            assert not (r["faculty_id"] == lv["faculty_id"] and on_leave), f"{lv['faculty_id']} assigned while on leave"

    per_session = Counter((r["session_id"], r["faculty_id"]) for r in roster)
    assert max(per_session.values()) == 1, "a teacher has two duties in one session"

    seating_rooms = {(r["session_id"], r["room_id"]) for r in store.final("seating")["summary_rows"]}
    covered = {(r["session_id"], r["room"]) for r in roster if r["role"] == "Invigilator"}
    assert seating_rooms <= covered, "an exam room has no invigilator"
