import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from getpass import getpass

from storage import DB_PATH, open_db

DB = DB_PATH
ITERATIONS = 600000

# Account security policy (single source of truth for every entry point)
MIN_PASSWORD_LENGTH = 10
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15

# Used so a login for an unknown username costs the same time as a real one
_DUMMY_SALT = secrets.token_hex(32)


def validate_password(password):
    """Raise ValueError with a user-friendly message if the password is too weak."""
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must contain at least {MIN_PASSWORD_LENGTH} characters."
        )

def connect():
    if not DB.exists():
        raise RuntimeError("Existing database not found.")

    conn = open_db(DB)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def initialize():
    with connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            role TEXT NOT NULL
                CHECK(role IN ('admin', 'hod', 'faculty')),
            faculty_id TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS approval_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            draft_id TEXT NOT NULL REFERENCES drafts(id),
            user_id INTEGER NOT NULL REFERENCES users(id),
            action TEXT NOT NULL
                CHECK(action IN ('Approved', 'Rejected', 'Published', 'Returned')),
            comments TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS login_attempts (
            key TEXT PRIMARY KEY,
            failures INTEGER NOT NULL DEFAULT 0,
            locked_until TEXT
        );
        """)


# ---------------------------------------------------------------------------
# Brute-force protection: stored in the database, so it applies across
# browser sessions (a new tab or cleared cookies does not reset it).
# ---------------------------------------------------------------------------
def _ensure_attempts_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS login_attempts (
            key TEXT PRIMARY KEY,
            failures INTEGER NOT NULL DEFAULT 0,
            locked_until TEXT
        )
    """)


def lockout_remaining(key):
    """Seconds until `key` (e.g. 'login:admin') may try again; 0 if not locked."""
    with connect() as conn:
        _ensure_attempts_table(conn)
        row = conn.execute(
            "SELECT locked_until FROM login_attempts WHERE key = ?", (key,)
        ).fetchone()

    if not row or not row["locked_until"]:
        return 0

    until = datetime.fromisoformat(row["locked_until"])
    remaining = (until - datetime.now(timezone.utc)).total_seconds()
    return max(0, int(remaining))


def _record_failure(key):
    with connect() as conn:
        _ensure_attempts_table(conn)
        conn.execute("""
            INSERT INTO login_attempts (key, failures) VALUES (?, 1)
            ON CONFLICT(key) DO UPDATE SET failures = failures + 1
        """, (key,))
        failures = conn.execute(
            "SELECT failures FROM login_attempts WHERE key = ?", (key,)
        ).fetchone()["failures"]

        if failures >= MAX_FAILED_ATTEMPTS:
            until = datetime.now(timezone.utc) + timedelta(minutes=LOCKOUT_MINUTES)
            conn.execute(
                "UPDATE login_attempts SET failures = 0, locked_until = ? WHERE key = ?",
                (until.isoformat(), key)
            )


def _clear_failures(key):
    with connect() as conn:
        _ensure_attempts_table(conn)
        conn.execute("DELETE FROM login_attempts WHERE key = ?", (key,))


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        ITERATIONS
    ).hex()

def create_user(username, full_name, password, role):
    username = username.strip().lower()
    full_name = full_name.strip()

    if not username or not full_name:
        raise ValueError("Username and name are required.")

    validate_password(password)

    if role not in ("admin", "hod"):
        raise ValueError("Invalid account role.")

    salt = secrets.token_hex(32)
    hashed = password_hash(password, salt)

    with connect() as conn:
        conn.execute("""
            INSERT INTO users
            (username, full_name, password_hash, salt, role)
            VALUES (?, ?, ?, ?, ?)
        """, (username, full_name, hashed, salt, role))

def authenticate(username, password):
    """Return the user dict, or None. Locked-out usernames always get None;
    call lockout_remaining('login:<username>') to show the wait time."""
    username = (username or "").strip().lower()
    key = "login:" + username

    if lockout_remaining(key):
        return None

    with connect() as conn:
        user = conn.execute("""
            SELECT * FROM users
            WHERE username = ? AND active = 1
        """, (username,)).fetchone()

    if not user:
        password_hash(password or "", _DUMMY_SALT)  # equal timing for unknown users
        _record_failure(key)
        return None

    hashed = password_hash(password or "", user["salt"])

    if not hmac.compare_digest(
        hashed, user["password_hash"]
    ):
        _record_failure(key)
        return None

    _clear_failures(key)

    return {
        "id": user["id"],
        "username": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
        "faculty_id": user["faculty_id"]
    }

DEMO_ACCOUNTS = {
    "admin": ("admin", "Administrator (Demo)"),
    "hod": ("hod", "Head of Department (Demo)"),
}


def demo_mode():
    """Password-free demo sign-in. On by default; VIIT_DEMO_MODE=false restores passwords."""
    import os
    value = os.getenv("VIIT_DEMO_MODE")
    if value is None:
        value = _streamlit_secret("VIIT_DEMO_MODE")
    if value is None or str(value).strip() == "":
        return True  # demonstration release: one-click demo logins by default
    return str(value).strip().lower() not in ("0", "false", "no", "off")


def _streamlit_secret(name):
    """Read a Streamlit Cloud secret, top level or inside any [section].
    Returns None outside Streamlit or when the secret is not set."""
    try:
        import streamlit as st
        secrets_ = st.secrets
        if name in secrets_:
            return secrets_[name]
        for section in secrets_.values():
            if hasattr(section, "get") and section.get(name) is not None:
                return section.get(name)
    except Exception:
        pass
    return None


def setup_demo_accounts():
    """Make sure the admin and hod accounts exist. Accounts created here get a
    random password nobody knows; in demo mode they are entered by button."""
    for role, (username, full_name) in DEMO_ACCOUNTS.items():
        with connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone()
        if not exists:
            try:
                create_user(username, full_name, secrets.token_urlsafe(24), role)
            except sqlite3.IntegrityError:
                pass


def demo_account(role):
    """Return the demo user for a role, or None when demo mode is off."""
    if not demo_mode() or role not in DEMO_ACCOUNTS:
        return None
    with connect() as conn:
        user = conn.execute(
            "SELECT id, username, full_name, role, faculty_id FROM users "
            "WHERE username = ? AND role = ? AND active = 1",
            (DEMO_ACCOUNTS[role][0], role)
        ).fetchone()
    return dict(user) if user else None


def setup_accounts():
    initialize()

    for username, role, label in [
        ("admin", "admin", "Administrator"),
        ("hod", "hod", "Head of Department")
    ]:
        with connect() as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE username = ?",
                (username,)
            ).fetchone()

        if existing:
            print(label, "account already exists.")
            continue

        print("\nCreate", label, "account")
        name = input("Enter full name: ").strip()

        while True:
            password = getpass("Create password: ")
            confirm = getpass("Confirm password: ")

            if password != confirm:
                print("Passwords do not match.")
                continue

            if len(password) < MIN_PASSWORD_LENGTH:
                print(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
                continue

            create_user(username, name, password, role)
            print(label, "account created successfully.")
            break

    print("\nACCOUNT SETUP COMPLETED")


def _sync_secret_password(username, password):
    """When a hosting secret password is CHANGED, apply it to the existing account.

    Only a fingerprint (salted PBKDF2 hash) of the last applied secret is kept.
    An unchanged secret leaves the account alone, so a password reset through
    the recovery screen is not overwritten on the next restart."""
    with connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS cloud_secret_state ("
            "username TEXT PRIMARY KEY, salt TEXT NOT NULL, fingerprint TEXT NOT NULL)"
        )
        row = conn.execute(
            "SELECT salt, fingerprint FROM cloud_secret_state WHERE username = ?",
            (username,)
        ).fetchone()

    if row and hmac.compare_digest(password_hash(password, row["salt"]), row["fingerprint"]):
        return  # secret unchanged since it was last applied

    with connect() as conn:
        user = conn.execute(
            "SELECT password_hash, salt FROM users WHERE username = ?",
            (username,)
        ).fetchone()
        account_matches = user and hmac.compare_digest(
            password_hash(password, user["salt"]), user["password_hash"]
        )
        if user and not account_matches:
            salt = secrets.token_hex(32)
            conn.execute(
                "UPDATE users SET password_hash = ?, salt = ? WHERE username = ?",
                (password_hash(password, salt), salt, username)
            )
        fp_salt = secrets.token_hex(32)
        conn.execute(
            "INSERT INTO cloud_secret_state(username, salt, fingerprint) VALUES (?, ?, ?) "
            "ON CONFLICT(username) DO UPDATE SET salt = excluded.salt, "
            "fingerprint = excluded.fingerprint",
            (username, fp_salt, password_hash(password, fp_salt))
        )
    _clear_failures("login:" + username)


_cloud_setup_key = None


def setup_cloud_accounts():
    import os
    global _cloud_setup_key

    accounts = [
        ("admin", "Administrator", "VIIT_ADMIN_PASSWORD", "admin"),
        ("hod", "Head of Department", "VIIT_HOD_PASSWORD", "hod")
    ]

    # Streamlit re-runs app.py on every interaction; only redo this slow,
    # hash-heavy setup when the process starts or a secret has changed.
    key = (str(DB), hashlib.sha256("|".join(
        os.getenv(env_key, "") for _, _, env_key, _ in accounts
    ).encode("utf-8")).hexdigest())
    if key == _cloud_setup_key and DB.exists():
        return

    for username, name, env_key, role in accounts:
        password = os.getenv(env_key)

        if not password:
            continue

        if len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(
                f"{env_key} requires at least {MIN_PASSWORD_LENGTH} characters. "
                "Update it in your hosting secrets / .env and restart."
            )

        with connect() as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE username = ?",
                (username,)
            ).fetchone()

        if existing:
            _sync_secret_password(username, password)
        else:
            try:
                create_user(username, name, password, role)
            except sqlite3.IntegrityError:
                with connect() as conn:
                    if not conn.execute(
                        "SELECT id FROM users WHERE username = ?",
                        (username,)
                    ).fetchone():
                        raise

    _cloud_setup_key = key


def reset_account_password(username, role, recovery_code, new_password):
    import os

    recovery_keys = {
        "admin": "VIIT_ADMIN_RECOVERY_CODE",
        "hod": "VIIT_HOD_RECOVERY_CODE"
    }

    if role not in recovery_keys:
        return False

    if username.strip().lower() != role:
        return False

    key = "reset:" + role
    if lockout_remaining(key):
        return False

    expected = os.getenv(recovery_keys[role], "")

    if len(expected) < 32:
        return False

    if not hmac.compare_digest(
        (recovery_code or "").encode("utf-8"),
        expected.encode("utf-8")
    ):
        _record_failure(key)
        return False

    if len(new_password or "") < MIN_PASSWORD_LENGTH:
        return False

    _clear_failures(key)

    salt = secrets.token_hex(32)
    hashed = password_hash(new_password, salt)

    with connect() as conn:
        result = conn.execute("""
            UPDATE users
            SET password_hash = ?, salt = ?
            WHERE username = ?
            AND role = ?
            AND active = 1
        """, (
            hashed,
            salt,
            username.strip().lower(),
            role
        ))

        return result.rowcount == 1

if __name__ == "__main__":
    setup_accounts()
