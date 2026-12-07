import pytest

pytest.importorskip("ortools")

import auth
import demo_seed
import storage
from storage import Store


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    db = tmp_path / "seed.db"
    monkeypatch.setattr(storage, "DB_PATH", db)
    monkeypatch.setattr(auth, "DB", db)
    monkeypatch.setattr(auth, "ITERATIONS", 1000)
    monkeypatch.setattr(demo_seed, "_done", False)
    monkeypatch.delenv("VIIT_DEMO_SEED", raising=False)
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    store = Store(db)
    auth.initialize()
    auth.setup_demo_accounts()
    return store


def test_seed_publishes_every_module_once(fresh):
    messages = demo_seed.seed_demo(fresh)
    assert messages == [f"{m}: published" for m in demo_seed.ORDER], messages
    for module in demo_seed.ORDER:
        assert fresh.final(module), module

    with fresh.connect() as c:
        actions = [r[0] for r in c.execute("SELECT action FROM approval_history ORDER BY id")]
    assert actions.count("Approved") == 5 and actions.count("Published") == 5

    # Second call in the same process does nothing
    assert demo_seed.seed_demo(fresh) == []


def test_seed_can_be_disabled(fresh, monkeypatch):
    monkeypatch.setenv("VIIT_DEMO_SEED", "false")
    assert demo_seed.seed_demo(fresh) == []
    assert not fresh.final("calendar")
