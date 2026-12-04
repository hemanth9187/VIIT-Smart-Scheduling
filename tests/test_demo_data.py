import json
from pathlib import Path
from validation import teaching_errors, seating_errors

def test_demo_data():
    d=json.loads((Path(__file__).resolve().parents[1]/"data/sample_data.json").read_text())
    assert not teaching_errors(d)
    rows=d["Exam_Students"]
    assert len(rows)==1330
    assert len({r["roll_no"] for r in rows})==242
    assert len({(r["session_id"],r["roll_no"]) for r in rows})==1330
    assert not seating_errors(d,{"seat_rows":rows})
    assert all((r["section_id"],r["subject_code"]) in {(s["section_id"],s["subject_code"]) for s in d["Subjects"]} for r in rows)
