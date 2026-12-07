import copy
import json
from pathlib import Path

from validation import teaching_errors

SAMPLE = json.loads((Path(__file__).resolve().parents[1] / "data/sample_data.json").read_text())


def data():
    return copy.deepcopy(SAMPLE)


def test_unknown_designation_reports_instead_of_crashing():
    d = data()
    d["Faculty"][0]["designation"] = "Visiting"
    d["Faculty"][0]["max_hours_per_week"] = ""
    fid = d["Faculty"][0]["faculty_id"]
    assert any(fid in e and "Workload_Norms" in e for e in teaching_errors(d))


def test_blank_designation_with_personal_limit_is_accepted():
    d = data()
    d["Faculty"][0]["designation"] = ""
    d["Faculty"][0]["max_hours_per_week"] = "40"
    assert not teaching_errors(d)


def test_blank_hours_reports_instead_of_crashing():
    d = data()
    d["Subjects"][0]["hours_per_week"] = ""
    assert any("hours_per_week" in e for e in teaching_errors(d))


def test_unknown_faculty_is_reported():
    d = data()
    d["Subjects"][0]["faculty_id"] = "F999"
    assert "Unknown faculty F999" in teaching_errors(d)


def test_missing_tabs_do_not_crash():
    assert teaching_errors({}) == []
