import pytest
import approval_service
import notification_service
import datasets
from storage import Store


@pytest.fixture
def environment(tmp_path, monkeypatch):
    store = Store(tmp_path / "test.db")

    with store.connect() as c:
        c.execute("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                full_name TEXT,
                role TEXT,
                active INTEGER
            )
        """)
        c.executemany(
            "INSERT INTO users VALUES (?, ?, ?, ?)",
            [
                (1, "Administrator", "admin", 1),
                (2, "HoD", "hod", 1),
                (3, "Inactive HoD", "hod", 0)
            ]
        )
        c.execute("""
            CREATE TABLE approval_history (
                id INTEGER PRIMARY KEY,
                draft_id TEXT,
                user_id INTEGER,
                action TEXT,
                comments TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

    monkeypatch.setattr(
        approval_service, "connect", store.connect
    )
    monkeypatch.setattr(datasets, "load_data", lambda: {})
    monkeypatch.setattr(
        notification_service, "connect", store.connect
    )


    return store


def test_exact_snapshot(environment):
    s = environment
    a = s.save("calendar", {"rows": [1]})
    b = s.save("calendar", {"rows": [2]})

    with pytest.raises(ValueError):
        approval_service.perform_action(1, b, "Published")

    notification_service.request_approval(
        1, a, "Please review"
    )

    approval_service.perform_action(2, a, "Approved")
    approval_service.perform_action(1, a, "Published")

    assert s.final("calendar") == {"rows": [1]}
    assert s.get(b)["status"] == "Pending"

    with pytest.raises(ValueError):
        approval_service.perform_action(1, a, "Published")

    with s.connect() as c:
        assert c.execute(
            "SELECT COUNT(*) FROM approval_history"
        ).fetchone()[0] == 2


def test_legacy_methods_blocked(environment):
    s = environment
    a = s.save("calendar", {"rows": [1]})

    with pytest.raises(PermissionError):
        s.approve(a)

    with pytest.raises(PermissionError):
        s.publish(a)

    assert s.get(a)["status"] == "Pending"
    assert not s.final("calendar")


@pytest.mark.parametrize("user,action", [
    (1, "Approved"),
    (1, "Rejected"),
    (1, "Returned"),
    (2, "Published"),
    (3, "Approved"),
    (-1, "Approved")
])
def test_unauthorized_actions(environment, user, action):
    s = environment
    a = s.save("calendar", {"rows": [1]})

    with pytest.raises(PermissionError):
        approval_service.perform_action(
            user, a, action, "Security test"
        )

    assert s.get(a)["status"] == "Pending"
    assert not s.final("calendar")

    with s.connect() as c:
        assert c.execute(
            "SELECT COUNT(*) FROM approval_history"
        ).fetchone()[0] == 0


@pytest.mark.parametrize("action", ["Approved", "Rejected"])
def test_request_required(environment, action):
    s = environment
    ident = s.save("calendar", {"rows": [1]})

    with pytest.raises(ValueError, match="Administrator approval request"):
        approval_service.perform_action(
            2, ident, action, "Test review"
        )

    assert s.get(ident)["status"] == "Pending"


def test_notification_workflow(environment):
    s = environment
    ident = s.save("calendar", {"rows": [1]})

    notification_service.request_approval(
        1, ident, "Please review"
    )

    hod_notifications = notification_service.get_notifications(2)

    assert len(hod_notifications) == 1
    assert hod_notifications[0]["title"] == "New Approval Request"
    assert hod_notifications[0]["is_read"] == 0

    approval_service.perform_action(
        2, ident, "Approved", "Reviewed"
    )

    hod_notifications = notification_service.get_notifications(2)
    assert hod_notifications[0]["is_read"] == 1

    admin_notifications = notification_service.get_notifications(1)
    assert admin_notifications[0]["title"] == "Approval Granted"

    approval_service.perform_action(
        1, ident, "Published", "Publication confirmed"
    )

    hod_notifications = notification_service.get_notifications(2)
    assert hod_notifications[0]["title"] == "Schedule Published"
    assert s.get(ident)["status"] == "Published"
    assert s.final("calendar") == {"rows": [1]}


def test_duplicate_request_blocked(environment):
    s = environment
    ident = s.save("calendar", {"rows": [1]})

    notification_service.request_approval(1, ident)

    with pytest.raises(ValueError, match="already requested"):
        notification_service.request_approval(1, ident)


def test_hod_cannot_request(environment):
    s = environment
    ident = s.save("calendar", {"rows": [1]})

    with pytest.raises(PermissionError):
        notification_service.request_approval(2, ident)


def test_outdated_publication_blocked(environment):
    s = environment
    old = s.save("calendar", {"rows": [1]})
    new = s.save("calendar", {"rows": [2]})

    for ident in (old, new):
        notification_service.request_approval(1, ident)
        approval_service.perform_action(2, ident, "Approved")

    approval_service.perform_action(1, new, "Published")

    with pytest.raises(ValueError, match="Outdated draft"):
        approval_service.perform_action(1, old, "Published")

    assert s.final("calendar") == {"rows": [2]}
