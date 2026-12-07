"""Download / restore a full copy of the SQLite database.

Streamlit Community Cloud wipes local files when the app restarts or is
redeployed. Until the app runs on persistent storage (VIIT_DB_PATH on a
mounted disk), an administrator can download a backup and restore it
after a restart, so users, drafts, approvals and history are not lost.
"""
import datetime
import sqlite3
import tempfile
from pathlib import Path

from storage import DB_PATH, open_db, persistent_storage_configured

REQUIRED_TABLES = {"users", "drafts", "finals"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024


def snapshot_bytes(path=None):
    """Consistent copy of the live database (safe while the app is running)."""
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "snapshot.db"
        with open_db(path or DB_PATH) as src, open_db(target) as dst:
            src.backup(dst)
        return target.read_bytes()


def check_backup(data):
    """Return a list of problems; an empty list means the file is safe to restore."""
    if not data:
        return ["The file is empty."]
    if len(data) > MAX_UPLOAD_BYTES:
        return ["The file is too large."]
    if not data.startswith(b"SQLite format 3\x00"):
        return ["This is not a VIIT database backup (.db) file."]
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "candidate.db"
        candidate.write_bytes(data)
        try:
            with open_db(candidate) as c:
                if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    return ["The backup file is damaged."]
                tables = {r[0] for r in c.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                missing = REQUIRED_TABLES - tables
                if missing:
                    return ["Missing tables: " + ", ".join(sorted(missing))]
                if not c.execute(
                        "SELECT 1 FROM users WHERE role='admin' AND active=1").fetchone():
                    return ["The backup has no active administrator account."]
        except sqlite3.DatabaseError as exc:
            return [f"Could not read the backup: {exc}"]
    return []


def restore_bytes(data, path=None):
    """Replace the live database contents with a checked backup.
    The current database is saved to backups/ first."""
    problems = check_backup(data)
    if problems:
        raise ValueError("; ".join(problems))
    live = Path(path or DB_PATH)
    safety = live.parent / "backups" / (
        "before_restore_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".db")
    safety.parent.mkdir(parents=True, exist_ok=True)
    if live.exists():
        with open_db(live) as src, open_db(safety) as dst:
            src.backup(dst)
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "restore.db"
        candidate.write_bytes(data)
        with open_db(candidate) as src, open_db(live) as dst:
            src.backup(dst)
    return safety


def render(user):
    import streamlit as st

    if user.get("role") != "admin":
        return

    st.divider()
    st.subheader("Database backup and restore")
    if persistent_storage_configured():
        st.caption(f"Persistent storage is configured ({DB_PATH.name}). "
                   "Backups are still recommended before major changes.")
    else:
        st.warning(
            "This deployment uses temporary storage. On Streamlit Community Cloud, "
            "users, drafts, approvals and history are wiped when the app restarts. "
            "Download a backup after important changes and restore it after a restart.")

    st.download_button(
        "Download database backup",
        data=snapshot_bytes(),
        file_name="viit_backup_" + datetime.date.today().isoformat() + ".db",
        mime="application/octet-stream",
    )

    upload = st.file_uploader("Restore from a backup file", type=["db"])
    if upload is not None:
        data = upload.getvalue()
        problems = check_backup(data)
        if problems:
            for p in problems:
                st.error(p)
            return
        st.info("Backup checked. Restoring replaces ALL current data, including user accounts. "
                "Everyone, including you, will be signed out.")
        confirm = st.checkbox("I understand that current data will be replaced")
        if st.button("Restore backup", type="primary", disabled=not confirm):
            restore_bytes(data)
            st.session_state.clear()
            st.success("Backup restored. Sign in again.")
            st.rerun()
