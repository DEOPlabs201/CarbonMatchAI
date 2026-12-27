"""Unified database connection helper supporting Cloud MySQL (PyMySQL) and SQLite fallback."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from carbonmatch.config import cfg


def mysql_enabled() -> bool:
    """Return True when MySQL connection settings are configured."""
    return cfg.mysql_enabled


def _parse_mysql_params() -> dict[str, Any]:
    if cfg.db_url:
        parsed = urlparse(cfg.db_url)
        return {
            "host": parsed.hostname or "",
            "port": int(parsed.port or 3306),
            "user": unquote(parsed.username or ""),
            "password": unquote(parsed.password or ""),
            "database": (parsed.path or "").lstrip("/") or "railway",
        }
    return {
        "host": cfg.db_host,
        "port": cfg.db_port,
        "user": cfg.db_username,
        "password": cfg.db_password,
        "database": cfg.db_name or "railway",
    }


def _to_mysql_placeholders(sql: str) -> str:
    return sql.replace("?", "%s")


class DBConnection:
    """Thin wrapper normalizing SQLite and PyMySQL connections to dict-like rows."""

    def __init__(self, raw_conn: Any, *, is_mysql: bool) -> None:
        self._conn = raw_conn
        self.is_mysql = is_mysql

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        if self.is_mysql:
            cur = self._conn.cursor()
            cur.execute(_to_mysql_placeholders(sql), tuple(params))
            return cur
        return self._conn.execute(sql, tuple(params))

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> Any:
        if not seq_of_params:
            return None
        if self.is_mysql:
            cur = self._conn.cursor()
            cur.executemany(
                _to_mysql_placeholders(sql),
                [tuple(row) for row in seq_of_params],
            )
            return cur
        return self._conn.executemany(sql, seq_of_params)

    def executescript(self, script: str) -> None:
        if self.is_mysql:
            cur = self._conn.cursor()
            for stmt in script.split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    cur.execute(cleaned)
        else:
            self._conn.executescript(script)


def _open_mysql_connection() -> Any:
    import pymysql
    import pymysql.cursors

    params = _parse_mysql_params()
    return pymysql.connect(
        host=params["host"],
        port=params["port"],
        user=params["user"],
        password=params["password"],
        database=params["database"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=15,
        read_timeout=60,
        write_timeout=60,
        autocommit=False,
    )


@contextmanager
def db_connection(db_path: Path | None = None) -> Iterator[DBConnection]:
    """Yield a transactional DBConnection backed by MySQL when configured, else SQLite."""
    if mysql_enabled():
        raw = _open_mysql_connection()
        wrapped = DBConnection(raw, is_mysql=True)
        try:
            yield wrapped
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()
    else:
        target = db_path or cfg.db_path
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(target, timeout=30)
        raw.row_factory = sqlite3.Row
        wrapped = DBConnection(raw, is_mysql=False)
        try:
            yield wrapped
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()


def db_error_types() -> tuple[type[BaseException], ...]:
    """Return tuple of DB exception classes to catch cleanly."""
    errors: list[type[BaseException]] = [sqlite3.Error]
    try:
        import pymysql

        errors.append(pymysql.MySQLError)
    except ImportError:
        pass
    return tuple(errors)
