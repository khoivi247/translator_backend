import sqlite3
from typing import Any, Iterable

from .config import settings

Params = Iterable[Any]


def _connect_remote():
    driver = settings.resolved_driver
    if driver == "turso_serverless":
        import turso_serverless

        return turso_serverless.connect(
            settings.turso_database_url,
            auth_token=settings.turso_auth_token,
        )

    import libsql

    return libsql.connect(
        database=settings.turso_database_url,
        auth_token=settings.turso_auth_token,
    )


def get_connection():
    if settings.resolved_driver == "sqlite":
        path = settings.local_database_file
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(path), check_same_thread=False)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    return _connect_remote()


def _row_to_dict(cursor, row):
    if row is None:
        return None
    if hasattr(row, "keys"):
        return dict(row)
    columns = [column[0] for column in (cursor.description or [])]
    return dict(zip(columns, row))


def fetch_one(connection, sql: str, params: Params = ()) -> dict | None:
    cursor = connection.execute(sql, tuple(params))
    return _row_to_dict(cursor, cursor.fetchone())


def fetch_all(connection, sql: str, params: Params = ()) -> list[dict]:
    cursor = connection.execute(sql, tuple(params))
    return [_row_to_dict(cursor, row) for row in cursor.fetchall()]


def execute(connection, sql: str, params: Params = ()) -> Any:
    cursor = connection.execute(sql, tuple(params))
    connection.commit()
    return cursor


def execute_returning(connection, sql: str, params: Params = ()) -> dict | None:
    cursor = connection.execute(sql, tuple(params))
    row = cursor.fetchone()
    connection.commit()
    return _row_to_dict(cursor, row)


def ping(connection) -> bool:
    result = fetch_one(connection, "SELECT 1 AS ok")
    return bool(result and result.get("ok") == 1)
