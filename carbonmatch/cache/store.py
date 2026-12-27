"""Content-hashed cache excluding global_id so identical elements share one decision (Section 9.8)."""

from __future__ import annotations

import json
import threading
from hashlib import sha256
from pathlib import Path
from typing import Any

from carbonmatch.db import db_connection, mysql_enabled
from carbonmatch.ifc.evidence import ElementRecord


def round_quantities(quantities: dict) -> tuple:
    return tuple(sorted((k, round(v.value, 4), v.unit) for k, v in quantities.items()))


def cache_key(
    record: ElementRecord,
    agent_name: str,
    prompt_version: str,
    model_id: str,
    context: str = "",
) -> str:
    signature = (
        record.ifc_class,
        record.predefined_type,
        record.declared_material,
        record.material_basis,
        round_quantities(record.quantities),
        record.evidence.stable_part(),
    )
    return sha256(
        repr((agent_name, signature, prompt_version, model_id, context)).encode()
    ).hexdigest()


class DecisionCache:
    def __init__(self, db_path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, Any] = {}
        self.db_path = db_path
        self.hits = 0
        self.misses = 0
        if self.db_path is not None or mysql_enabled():
            with db_connection(self.db_path) as conn:
                if conn.is_mysql:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS decision_cache (
                            cache_key VARCHAR(128) PRIMARY KEY,
                            payload_json LONGTEXT NOT NULL,
                            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                                ON UPDATE CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                        """
                    )
                else:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS decision_cache (
                            cache_key TEXT PRIMARY KEY,
                            payload_json TEXT NOT NULL,
                            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                        )
                        """
                    )

    def get(self, key: str) -> Any | None:
        with self._lock:
            if key in self._store:
                self.hits += 1
                return self._store[key]
            if self.db_path is not None or mysql_enabled():
                with db_connection(self.db_path) as conn:
                    row = conn.execute(
                        "SELECT payload_json FROM decision_cache WHERE cache_key = ?",
                        (key,),
                    ).fetchone()
                if row is not None:
                    raw = row["payload_json"]
                    value = json.loads(raw)
                    self._store[key] = value
                    self.hits += 1
                    return value
            self.misses += 1
            return None

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._store[key] = value
            if self.db_path is not None or mysql_enabled():
                payload = json.dumps(value, ensure_ascii=False, allow_nan=False)
                with db_connection(self.db_path) as conn:
                    if conn.is_mysql:
                        conn.execute(
                            """
                            INSERT INTO decision_cache (cache_key, payload_json, updated_at)
                            VALUES (?, ?, CURRENT_TIMESTAMP)
                            ON DUPLICATE KEY UPDATE
                                payload_json = VALUES(payload_json),
                                updated_at = CURRENT_TIMESTAMP
                            """,
                            (key, payload),
                        )
                    else:
                        conn.execute(
                            """
                            INSERT INTO decision_cache (cache_key, payload_json, updated_at)
                            VALUES (?, ?, CURRENT_TIMESTAMP)
                            ON CONFLICT(cache_key) DO UPDATE SET
                                payload_json = excluded.payload_json,
                                updated_at = excluded.updated_at
                            """,
                            (key, payload),
                        )
