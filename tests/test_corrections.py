import json
from pathlib import Path
from validation import teaching_errors,seating_errors

def test_sample_validation():
    d=json.loads((Path(__file__).resolve().parents[1]/'data/invalid_sample_fixture.json').read_text())
    assert any('F02' in e for e in teaching_errors(d))
    assert any('S03' in e for e in seating_errors(d,{}))
