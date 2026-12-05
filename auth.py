import hashlib
import hmac
import secrets
import sqlite3
from pathlib import Path
from getpass import getpass

DB = Path(__file__).resolve().parent / "data" / "viit.db"
ITERATIONS = 600000

def connect():
    if not DB.exists():
        raise RuntimeError("Existing database not found.")

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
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
        """)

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

    if len(password) < 6:
        raise ValueError(
            "Password must contain at least 6 characters."
        )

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
    with connect() as conn:
        user = conn.execute("""
            SELECT * FROM users
            WHERE username = ? AND active = 1
        """, (username.strip().lower(),)).fetchone()

    if not user:
        return None

    hashed = password_hash(password, user["salt"])

    if not hmac.compare_digest(
        hashed, user["password_hash"]
    ):
        return None

    return {
        "id": user["id"],
        "username": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
        "faculty_id": user["faculty_id"]
    }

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

            if len(password) < 6:
                print("Use at least 6 characters.")
                continue

            create_user(username, name, password, role)
            print(label, "account created successfully.")
            break

    print("\nACCOUNT SETUP COMPLETED")


def setup_cloud_accounts():
    import os

    accounts = [
        ("admin", "Administrator", "VIIT_ADMIN_PASSWORD", "admin"),
        ("hod", "Head of Department", "VIIT_HOD_PASSWORD", "hod")
    ]

    for username, name, env_key, role in accounts:
        password = os.getenv(env_key)

        if not password:
            continue

        if len(password) < 6:
            raise ValueError(
                f"{env_key} requires at least 6 characters."
            )

        with connect() as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE username = ?",
                (username,)
            ).fetchone()

        if not existing:
            try:
                create_user(username, name, password, role)
            except sqlite3.IntegrityError:
                with connect() as conn:
                    if not conn.execute(
                        "SELECT id FROM users WHERE username = ?",
                        (username,)
                    ).fetchone():
                        raise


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

    expected = os.getenv(recovery_keys[role], "")

    if len(expected) < 32:
        return False

    if not hmac.compare_digest(
        recovery_code.encode("utf-8"),
        expected.encode("utf-8")
    ):
        return False

    if len(new_password) < 6:
        return False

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
