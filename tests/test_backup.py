import sqlite3

import pytest

import db_backup
from storage import Store, open_db


def make_db(path, admin=True):
    store = Store(path)
    with store.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, role TEXT, active INTEGER)")
        if admin:
            c.execute("INSERT INTO users(username, role, active) VALUES ('admin', 'admin', 1)")
    return store


def test_connections_close_after_with_block(tmp_path):
    with open_db(tmp_path / "x.db") as c:
        c.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        c.execute("SELECT 1")


def test_backup_and_restore_round_trip(tmp_path):
    live = make_db(tmp_path / "live.db")
    draft = live.save("calendar", {"rows": [1]})
    backup = db_backup.snapshot_bytes(live.path)
    assert db_backup.check_backup(backup) == []

    # Simulate a restart that wiped the data
    live.path.unlink()
    make_db(live.path)
    with pytest.raises(ValueError):
        live.get(draft)

    safety = db_backup.restore_bytes(backup, live.path)
    assert safety.exists()
    assert live.get(draft)["payload"] == {"rows": [1]}


def test_rejects_non_database_file():
    assert db_backup.check_backup(b"hello world")


def test_rejects_backup_without_admin(tmp_path):
    store = make_db(tmp_path / "noadmin.db", admin=False)
    assert db_backup.check_backup(db_backup.snapshot_bytes(store.path))
