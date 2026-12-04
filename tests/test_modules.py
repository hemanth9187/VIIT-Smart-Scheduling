import pytest
pytest.importorskip('ortools')
from modules import run,pdf_for
from storage import Store
from datasets import load_data
from validation import teaching_errors,seating_errors
import json
from pathlib import Path

def sample():
    return json.loads((Path(__file__).resolve().parents[1]/'data/invalid_sample_fixture.json').read_text())

def test_sample_blocks_invalid_inputs(tmp_path):
    d=sample(); s=Store(tmp_path/'test.db')
    assert 'draft_id' in run('calendar',s,d)
    assert 'error' in run('timetable',s,d)
    assert 'error' in run('seating',s,d)
    assert 'error' in run('roster',s,d)
