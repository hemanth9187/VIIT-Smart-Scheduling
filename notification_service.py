from auth import connect


def ensure_tables(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS approval_requests (
            draft_id TEXT PRIMARY KEY,
            requested_by INTEGER NOT NULL,
            comments TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipient_id INTEGER NOT NULL,
            sender_id INTEGER NOT NULL,
            draft_id TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            is_read INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)


def account(conn, user_id):
    user = conn.execute(
        "SELECT id, full_name, role FROM users "
        "WHERE id=? AND active=1",
        (user_id,)
    ).fetchone()

    if not user:
        raise PermissionError("Invalid account.")

    return user


def initialize():
    with connect() as conn:
        ensure_tables(conn)


def notify(conn, recipient, sender, draft_id,
           title, message):

    conn.execute("""
        INSERT INTO notifications
        (recipient_id, sender_id, draft_id, title, message)
        VALUES (?, ?, ?, ?, ?)
    """, (
        recipient, sender, draft_id, title, message
    ))


def request_approval(user_id, draft_id, comments=""):
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure_tables(conn)

        user = account(conn, user_id)

        if user["role"] != "admin":
            raise PermissionError(
                "Administrator access required."
            )

        draft = conn.execute(
            "SELECT * FROM drafts WHERE id=?",
            (draft_id,)
        ).fetchone()

        if not draft or draft["status"] != "Pending":
            raise ValueError(
                "Only pending schedules can be submitted."
            )

        stale = conn.execute("""
            SELECT 1 FROM finals f
            JOIN drafts a ON a.id=f.draft_id
            JOIN drafts b ON b.id=?
            WHERE f.module=b.module
            AND (
                a.created>b.created OR
                (a.created=b.created AND a.rowid>b.rowid)
            )
        """, (draft_id,)).fetchone()

        if stale:
            raise ValueError(
                "This is a previous version."
            )

        existing = conn.execute(
            "SELECT 1 FROM approval_requests "
            "WHERE draft_id=?",
            (draft_id,)
        ).fetchone()

        if existing:
            raise ValueError(
                "Approval already requested."
            )

        recipients = conn.execute(
            "SELECT id FROM users "
            "WHERE role='hod' AND active=1"
        ).fetchall()

        if not recipients:
            raise ValueError(
                "No active HoD account is available."
            )

        conn.execute("""
            INSERT INTO approval_requests
            (draft_id, requested_by, comments)
            VALUES (?, ?, ?)
        """, (draft_id, user_id, comments))

        for recipient in recipients:
            notify(
                conn, recipient["id"], user_id,
                draft_id, "New Approval Request",
                user["full_name"]
                + " has requested approval for "
                + draft["module"].title()
                + ". " + comments
            )


def requested_ids():
    with connect() as conn:
        ensure_tables(conn)
        return {
            r["draft_id"] for r in conn.execute(
                "SELECT draft_id FROM approval_requests"
            )
        }


def get_notifications(user_id):
    with connect() as conn:
        ensure_tables(conn)
        account(conn, user_id)

        rows = conn.execute("""
            SELECT n.*, d.module, d.status,
                   u.full_name AS sender_name
            FROM notifications n
            JOIN drafts d ON d.id=n.draft_id
            JOIN users u ON u.id=n.sender_id
            WHERE n.recipient_id=?
            ORDER BY n.id DESC
        """, (user_id,)).fetchall()

        return [dict(r) for r in rows]


def mark_read(user_id, notification_id=None):
    with connect() as conn:
        ensure_tables(conn)
        account(conn, user_id)

        if notification_id is None:
            conn.execute(
                "UPDATE notifications SET is_read=1 "
                "WHERE recipient_id=?",
                (user_id,)
            )
        else:
            conn.execute(
                "UPDATE notifications SET is_read=1 "
                "WHERE recipient_id=? AND id=?",
                (user_id, notification_id)
            )


def record_action(conn, user, draft, action, comments):
    ensure_tables(conn)

    conn.execute("""
        UPDATE notifications SET is_read=1
        WHERE recipient_id=? AND draft_id=?
    """, (user["id"], draft["id"]))


    if action == "Published":
        recipients = conn.execute(
            "SELECT id FROM users "
            "WHERE role='hod' AND active=1"
        ).fetchall()
    else:
        request = conn.execute("""
            SELECT u.id FROM approval_requests r
            JOIN users u ON u.id=r.requested_by
            WHERE r.draft_id=? AND u.active=1
            AND u.role='admin'
        """, (draft["id"],)).fetchone()

        recipients = [request] if request else conn.execute(
            "SELECT id FROM users "
            "WHERE role='admin' AND active=1"
        ).fetchall()

    titles = {
        "Approved": "Approval Granted",
        "Rejected": "Approval Rejected",
        "Returned": "Correction Requested",
        "Published": "Schedule Published"
    }

    for recipient in recipients:
        notify(
            conn, recipient["id"], user["id"],
            draft["id"],
            titles.get(action, action),
            user["full_name"] + " — "
            + draft["module"].title()
            + " — " + action
            + (". Comments: " + comments if comments else "")
        )
