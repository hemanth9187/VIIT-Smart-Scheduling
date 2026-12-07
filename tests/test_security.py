from datetime import datetime, timedelta, timezone

import pytest

import auth
from storage import Store


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    Store(tmp_path / "auth.db")
    monkeypatch.setattr(auth, "DB", tmp_path / "auth.db")
    monkeypatch.setattr(auth, "ITERATIONS", 1000)
    monkeypatch.setenv("VIIT_ADMIN_RECOVERY_CODE", "recovery-code-0123456789abcdefghijkl")
    auth.initialize()
    auth.create_user("admin", "Administrator", "correct-horse-1", "admin")
    return auth


def test_short_password_rejected(accounts):
    with pytest.raises(ValueError):
        accounts.create_user("hod", "HoD", "short", "hod")


def test_correct_password_signs_in(accounts):
    assert accounts.authenticate("admin", "correct-horse-1")


def test_lockout_after_repeated_failures(accounts):
    for _ in range(accounts.MAX_FAILED_ATTEMPTS):
        assert accounts.authenticate("admin", "wrong-password") is None
    assert accounts.lockout_remaining("login:admin") > 0
    # Even the right password is refused while locked
    assert accounts.authenticate("admin", "correct-horse-1") is None


def test_lock_expires(accounts):
    for _ in range(accounts.MAX_FAILED_ATTEMPTS):
        accounts.authenticate("admin", "wrong-password")
    past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    with accounts.connect() as c:
        c.execute("UPDATE login_attempts SET locked_until=? WHERE key='login:admin'", (past,))
    assert accounts.lockout_remaining("login:admin") == 0
    assert accounts.authenticate("admin", "correct-horse-1")


def test_unknown_user_is_rejected(accounts):
    assert accounts.authenticate("nobody", "whatever-password") is None


def test_recovery_code_flow(accounts):
    assert not accounts.reset_account_password("admin", "admin", "bad-code", "new-password-1")
    assert not accounts.reset_account_password("admin", "admin", "recovery-code-0123456789abcdefghijkl", "short")
    assert accounts.reset_account_password("admin", "admin", "recovery-code-0123456789abcdefghijkl", "new-password-1")
    assert accounts.authenticate("admin", "new-password-1")


def test_recovery_lockout(accounts):
    for _ in range(accounts.MAX_FAILED_ATTEMPTS):
        accounts.reset_account_password("admin", "admin", "bad-code", "new-password-1")
    assert not accounts.reset_account_password("admin", "admin", "recovery-code-0123456789abcdefghijkl", "new-password-1")


def restart(accounts, monkeypatch):
    monkeypatch.setattr(accounts, "_cloud_setup_key", None)
    accounts.setup_cloud_accounts()


def test_changed_secret_updates_existing_account(accounts, monkeypatch):
    monkeypatch.setenv("VIIT_HOD_PASSWORD", "old-hod-password")
    restart(accounts, monkeypatch)
    assert accounts.authenticate("hod", "old-hod-password")

    monkeypatch.setenv("VIIT_HOD_PASSWORD", "new-hod-password")
    restart(accounts, monkeypatch)
    assert accounts.authenticate("hod", "new-hod-password")
    assert accounts.authenticate("hod", "old-hod-password") is None


def test_unchanged_secret_keeps_recovery_reset(accounts, monkeypatch):
    monkeypatch.setenv("VIIT_ADMIN_PASSWORD", "admin-secret-pw")
    restart(accounts, monkeypatch)
    assert accounts.authenticate("admin", "admin-secret-pw")

    assert accounts.reset_account_password(
        "admin", "admin", "recovery-code-0123456789abcdefghijkl", "reset-by-user-1")
    restart(accounts, monkeypatch)
    assert accounts.authenticate("admin", "reset-by-user-1")


def test_short_secret_stops_startup(accounts, monkeypatch):
    monkeypatch.setenv("VIIT_HOD_PASSWORD", "short")
    with pytest.raises(ValueError, match="VIIT_HOD_PASSWORD"):
        restart(accounts, monkeypatch)


def test_demo_accounts_need_demo_mode(accounts, monkeypatch):
    accounts.setup_demo_accounts()
    monkeypatch.setenv("VIIT_DEMO_MODE", "false")
    assert accounts.demo_account("hod") is None

    monkeypatch.delenv("VIIT_DEMO_MODE", raising=False)  # default: on
    assert accounts.demo_account("hod")["role"] == "hod"

    monkeypatch.setenv("VIIT_DEMO_MODE", "true")
    assert accounts.demo_account("admin")["role"] == "admin"
    assert accounts.demo_account("hod")["role"] == "hod"
    assert accounts.demo_account("faculty") is None
