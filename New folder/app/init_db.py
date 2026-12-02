from .db import get_connection
from .schema import SCHEMA_STATEMENTS


def _table_columns(connection, table: str) -> set[str]:
    cursor = connection.execute(f"PRAGMA table_info({table})")
    return {row[1] for row in cursor.fetchall()}


def _ensure_column(connection, table: str, column: str, definition: str) -> None:
    if column not in _table_columns(connection, table):
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    connection = get_connection()
    try:
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)

        _ensure_column(connection, "users", "username", "TEXT")
        _ensure_column(connection, "users", "last_checkin_at", "TEXT")
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username "
            "ON users(username) WHERE username IS NOT NULL"
        )
        connection.commit()
    finally:
        connection.close()


if __name__ == "__main__":
    init_db()
    print("Database schema is ready.")
