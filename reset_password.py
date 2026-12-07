import secrets
from getpass import getpass
from auth import connect, password_hash, MIN_PASSWORD_LENGTH

print("\n===== VIIT PASSWORD RESET =====")
print("1. Administrator")
print("2. Head of Department (HoD)")

choice = input("Select account (1 or 2): ").strip()

accounts = {"1": "admin", "2": "hod"}

if choice not in accounts:
    raise SystemExit("Invalid selection.")

username = accounts[choice]

with connect() as conn:
    user = conn.execute(
        "SELECT id FROM users WHERE username = ?",
        (username,)
    ).fetchone()

if not user:
    raise SystemExit("Account not found.")

while True:
    password = getpass("Enter new password: ")
    confirm = getpass("Confirm new password: ")

    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
        continue

    if password != confirm:
        print("Passwords do not match. Try again.")
        continue

    break

salt = secrets.token_hex(32)
hashed = password_hash(password, salt)

with connect() as conn:
    conn.execute("""
        UPDATE users
        SET password_hash = ?, salt = ?
        WHERE username = ?
    """, (hashed, salt, username))

print("\nSUCCESS: Password reset completed.")
print("Username:", username)
print("Existing database records are unchanged.")
