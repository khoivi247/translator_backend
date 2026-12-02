from .config import settings
from .db import execute, fetch_one, get_connection
from .init_db import init_db
from .security import hash_password


def seed_admin() -> None:
    username = (settings.admin_username or "").strip().lower() or None
    email = (settings.admin_email or "").strip().lower()
    password = settings.admin_password or ""

    if not email or not password:
        print("Skip: set ADMIN_EMAIL and ADMIN_PASSWORD in .env")
        return

    init_db()
    connection = get_connection()
    try:
        existing = fetch_one(connection, "SELECT id FROM users WHERE email = ?", (email,))
        password_hash = hash_password(password)
        if existing:
            execute(
                connection,
                "UPDATE users SET name = ?, username = ?, password_hash = ?, role = 'admin', "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (username or "Admin", username, password_hash, existing["id"]),
            )
            print(f"Admin account updated: {username or email}")
            return

        execute(
            connection,
            "INSERT INTO users (name, username, email, password_hash, role, credits) "
            "VALUES (?, ?, ?, ?, 'admin', 1000)",
            (username or "Admin", username, email, password_hash),
        )
        print(f"Admin account created: {username or email}")
    finally:
        connection.close()


if __name__ == "__main__":
    seed_admin()
