"""SQLite persistence for GUI workspaces and execution history."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from carbonmatch.db import DBConnection, db_connection, mysql_enabled


class SQLiteWorkspaceStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path
        if self.db_path is not None and not mysql_enabled():
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as conn:
            if conn.is_mysql:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS gui_workspaces (
                        workspace_id VARCHAR(64) PRIMARY KEY,
                        name VARCHAR(255),
                        created_at VARCHAR(64) NOT NULL,
                        updated_at VARCHAR(64) NOT NULL,
                        input_fingerprint VARCHAR(128),
                        ifc_name VARCHAR(512),
                        ifc_bytes LONGBLOB,
                        ifc_storage_key VARCHAR(1024),
                        ifc_size_bytes BIGINT,
                        use_uploaded_epd INT NOT NULL DEFAULT 0,
                        epd_name VARCHAR(512),
                        epd_bytes LONGBLOB,
                        current_run_id VARCHAR(64),
                        approved_proxy_targets_json LONGTEXT NOT NULL
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                    CREATE TABLE IF NOT EXISTS gui_runs (
                        workspace_id VARCHAR(64) NOT NULL,
                        run_id VARCHAR(64) NOT NULL,
                        started_at VARCHAR(64) NOT NULL,
                        completed_at VARCHAR(64),
                        status VARCHAR(32) NOT NULL,
                        summary_json LONGTEXT,
                        error_text LONGTEXT,
                        PRIMARY KEY (workspace_id, run_id),
                        FOREIGN KEY (workspace_id)
                            REFERENCES gui_workspaces(workspace_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                    CREATE TABLE IF NOT EXISTS gui_execution_events (
                        workspace_id VARCHAR(64) NOT NULL,
                        run_id VARCHAR(64) NOT NULL,
                        sequence INT NOT NULL,
                        event_json LONGTEXT NOT NULL,
                        PRIMARY KEY (workspace_id, run_id, sequence),
                        FOREIGN KEY (workspace_id, run_id)
                            REFERENCES gui_runs(workspace_id, run_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                    CREATE TABLE IF NOT EXISTS gui_review_state (
                        workspace_id VARCHAR(64) NOT NULL,
                        review_key VARCHAR(255) NOT NULL,
                        state_type VARCHAR(32) NOT NULL,
                        payload_json LONGTEXT NOT NULL,
                        PRIMARY KEY (workspace_id, review_key, state_type),
                        FOREIGN KEY (workspace_id)
                            REFERENCES gui_workspaces(workspace_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                    CREATE TABLE IF NOT EXISTS epd_corpora (
                        corpus_hash VARCHAR(128) PRIMARY KEY,
                        source_name VARCHAR(512) NOT NULL,
                        corpus_json LONGTEXT NOT NULL,
                        record_count INT NOT NULL,
                        created_at VARCHAR(64) NOT NULL,
                        updated_at VARCHAR(64) NOT NULL
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                    CREATE TABLE IF NOT EXISTS epd_records (
                        corpus_hash VARCHAR(128) NOT NULL,
                        epd_id VARCHAR(255) NOT NULL,
                        name TEXT NOT NULL,
                        material_class VARCHAR(255) NOT NULL,
                        tier_type VARCHAR(64) NOT NULL,
                        declared_unit VARCHAR(64) NOT NULL,
                        gwp_total DOUBLE NOT NULL,
                        valid_until VARCHAR(64) NOT NULL,
                        country VARCHAR(32) NOT NULL,
                        source VARCHAR(255) NOT NULL,
                        record_json LONGTEXT NOT NULL,
                        PRIMARY KEY (corpus_hash, epd_id),
                        FOREIGN KEY (corpus_hash)
                            REFERENCES epd_corpora(corpus_hash)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                    CREATE TABLE IF NOT EXISTS workspace_epd_corpora (
                        workspace_id VARCHAR(64) NOT NULL,
                        corpus_hash VARCHAR(128) NOT NULL,
                        PRIMARY KEY (workspace_id, corpus_hash),
                        FOREIGN KEY (workspace_id)
                            REFERENCES gui_workspaces(workspace_id),
                        FOREIGN KEY (corpus_hash)
                            REFERENCES epd_corpora(corpus_hash)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                    """
                )
            else:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS gui_workspaces (
                        workspace_id TEXT PRIMARY KEY,
                        name TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        input_fingerprint TEXT,
                        ifc_name TEXT,
                        ifc_bytes BLOB,
                        ifc_storage_key TEXT,
                        ifc_size_bytes INTEGER,
                        use_uploaded_epd INTEGER NOT NULL DEFAULT 0,
                        epd_name TEXT,
                        epd_bytes BLOB,
                        current_run_id TEXT,
                        approved_proxy_targets_json TEXT NOT NULL DEFAULT '[]'
                    );
                    CREATE TABLE IF NOT EXISTS gui_runs (
                        workspace_id TEXT NOT NULL,
                        run_id TEXT NOT NULL,
                        started_at TEXT NOT NULL,
                        completed_at TEXT,
                        status TEXT NOT NULL,
                        summary_json TEXT,
                        error_text TEXT,
                        PRIMARY KEY (workspace_id, run_id),
                        FOREIGN KEY (workspace_id)
                            REFERENCES gui_workspaces(workspace_id)
                    );
                    CREATE TABLE IF NOT EXISTS gui_execution_events (
                        workspace_id TEXT NOT NULL,
                        run_id TEXT NOT NULL,
                        sequence INTEGER NOT NULL,
                        event_json TEXT NOT NULL,
                        PRIMARY KEY (workspace_id, run_id, sequence),
                        FOREIGN KEY (workspace_id, run_id)
                            REFERENCES gui_runs(workspace_id, run_id)
                    );
                    CREATE TABLE IF NOT EXISTS gui_review_state (
                        workspace_id TEXT NOT NULL,
                        review_key TEXT NOT NULL,
                        state_type TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        PRIMARY KEY (workspace_id, review_key, state_type),
                        FOREIGN KEY (workspace_id)
                            REFERENCES gui_workspaces(workspace_id)
                    );
                    CREATE TABLE IF NOT EXISTS epd_corpora (
                        corpus_hash TEXT PRIMARY KEY,
                        source_name TEXT NOT NULL,
                        corpus_json TEXT NOT NULL,
                        record_count INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS epd_records (
                        corpus_hash TEXT NOT NULL,
                        epd_id TEXT NOT NULL,
                        name TEXT NOT NULL,
                        material_class TEXT NOT NULL,
                        tier_type TEXT NOT NULL,
                        declared_unit TEXT NOT NULL,
                        gwp_total REAL NOT NULL,
                        valid_until TEXT NOT NULL,
                        country TEXT NOT NULL,
                        source TEXT NOT NULL,
                        record_json TEXT NOT NULL,
                        PRIMARY KEY (corpus_hash, epd_id),
                        FOREIGN KEY (corpus_hash)
                            REFERENCES epd_corpora(corpus_hash)
                    );
                    CREATE TABLE IF NOT EXISTS workspace_epd_corpora (
                        workspace_id TEXT NOT NULL,
                        corpus_hash TEXT NOT NULL,
                        PRIMARY KEY (workspace_id, corpus_hash),
                        FOREIGN KEY (workspace_id)
                            REFERENCES gui_workspaces(workspace_id),
                        FOREIGN KEY (corpus_hash)
                            REFERENCES epd_corpora(corpus_hash)
                    );
                    """
                )
                cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(gui_workspaces)").fetchall()
                }
                if "name" not in cols:
                    conn.execute("ALTER TABLE gui_workspaces ADD COLUMN name TEXT")
                if "ifc_storage_key" not in cols:
                    conn.execute("ALTER TABLE gui_workspaces ADD COLUMN ifc_storage_key TEXT")
                if "ifc_size_bytes" not in cols:
                    conn.execute("ALTER TABLE gui_workspaces ADD COLUMN ifc_size_bytes INTEGER")

    @contextmanager
    def _connection(self) -> Iterator[DBConnection]:
        with db_connection(self.db_path) as conn:
            yield conn

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    def create_workspace(self, workspace_id: str) -> None:
        now = self._now()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO gui_workspaces (
                    workspace_id, created_at, updated_at, approved_proxy_targets_json
                )
                VALUES (?, ?, ?, '[]')
                """,
                (workspace_id, now, now),
            )

    def workspace_exists(self, workspace_id: str) -> bool:
        with self._connection() as conn:
            return (
                conn.execute(
                    "SELECT 1 FROM gui_workspaces WHERE workspace_id = ?",
                    (workspace_id,),
                ).fetchone()
                is not None
            )

    def list_workspaces(self) -> list[dict[str, str | None]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT workspace_id, name, ifc_name, created_at, updated_at
                FROM gui_workspaces
                ORDER BY updated_at DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def rename_workspace(self, workspace_id: str, name: str) -> bool:
        with self._connection() as conn:
            cur = conn.execute(
                """
                UPDATE gui_workspaces
                SET name = ?, updated_at = ?
                WHERE workspace_id = ?
                """,
                (name, self._now(), workspace_id),
            )
            return cur.rowcount > 0

    def delete_workspace(self, workspace_id: str) -> bool:
        with self._connection() as conn:
            if (
                conn.execute(
                    "SELECT 1 FROM gui_workspaces WHERE workspace_id = ?",
                    (workspace_id,),
                ).fetchone()
                is None
            ):
                return False
            conn.execute(
                "DELETE FROM gui_execution_events WHERE workspace_id = ?",
                (workspace_id,),
            )
            conn.execute(
                "DELETE FROM gui_review_state WHERE workspace_id = ?",
                (workspace_id,),
            )
            conn.execute(
                "DELETE FROM gui_runs WHERE workspace_id = ?",
                (workspace_id,),
            )
            conn.execute(
                "DELETE FROM workspace_epd_corpora WHERE workspace_id = ?",
                (workspace_id,),
            )
            conn.execute(
                "DELETE FROM gui_workspaces WHERE workspace_id = ?",
                (workspace_id,),
            )
            return True

    def save_inputs(
        self,
        workspace_id: str,
        *,
        fingerprint: str,
        ifc_name: str,
        ifc_bytes: bytes | None,
        use_uploaded_epd: bool,
        epd_name: str | None,
        epd_bytes: bytes | None,
        ifc_storage_key: str | None = None,
        ifc_size_bytes: int | None = None,
    ) -> bool:
        computed_size = (
            ifc_size_bytes
            if ifc_size_bytes is not None
            else (len(ifc_bytes) if ifc_bytes is not None else 0)
        )
        with self._connection() as conn:
            row = conn.execute(
                "SELECT input_fingerprint FROM gui_workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Unknown SQLite workspace: {workspace_id}")
            changed = row["input_fingerprint"] != fingerprint
            if changed:
                conn.execute(
                    """
                    UPDATE gui_workspaces
                    SET input_fingerprint = ?, ifc_name = ?, ifc_bytes = ?,
                        ifc_storage_key = ?, ifc_size_bytes = ?,
                        use_uploaded_epd = ?, epd_name = ?, epd_bytes = ?,
                        current_run_id = NULL, updated_at = ?
                    WHERE workspace_id = ?
                    """,
                    (
                        fingerprint,
                        ifc_name,
                        ifc_bytes,
                        ifc_storage_key,
                        computed_size,
                        int(use_uploaded_epd),
                        epd_name,
                        epd_bytes,
                        self._now(),
                        workspace_id,
                    ),
                )
                conn.execute(
                    "DELETE FROM gui_review_state WHERE workspace_id = ?",
                    (workspace_id,),
                )
                conn.execute(
                    """
                    UPDATE gui_workspaces
                    SET approved_proxy_targets_json = '[]'
                    WHERE workspace_id = ?
                    """,
                    (workspace_id,),
                )
            else:
                conn.execute(
                    """
                    UPDATE gui_workspaces
                    SET ifc_name = ?, ifc_bytes = ?, ifc_storage_key = ?,
                        ifc_size_bytes = ?, use_uploaded_epd = ?, epd_name = ?,
                        updated_at = ?
                    WHERE workspace_id = ?
                    """,
                    (
                        ifc_name,
                        ifc_bytes,
                        ifc_storage_key,
                        computed_size,
                        int(use_uploaded_epd),
                        epd_name,
                        self._now(),
                        workspace_id,
                    ),
                )
        return changed

    def save_epd_corpus(
        self,
        workspace_id: str | None,
        *,
        source_name: str,
        records: list[dict[str, Any]],
    ) -> str:
        """Persist normalized EPD records as individual rows in epd_records (no giant corpus_json blob)."""
        corpus_json = json.dumps(
            records,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        corpus_hash = sha256(corpus_json.encode("utf-8")).hexdigest()
        now = self._now()
        with self._connection() as conn:
            if conn.is_mysql:
                conn.execute(
                    """
                    INSERT INTO epd_corpora (
                        corpus_hash, source_name, corpus_json, record_count,
                        created_at, updated_at
                    ) VALUES (?, ?, '', ?, ?, ?)
                    ON DUPLICATE KEY UPDATE
                        source_name = VALUES(source_name),
                        corpus_json = '',
                        record_count = VALUES(record_count),
                        updated_at = VALUES(updated_at)
                    """,
                    (corpus_hash, source_name, len(records), now, now),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO epd_corpora (
                        corpus_hash, source_name, corpus_json, record_count,
                        created_at, updated_at
                    ) VALUES (?, ?, '', ?, ?, ?)
                    ON CONFLICT(corpus_hash) DO UPDATE SET
                        source_name = excluded.source_name,
                        corpus_json = '',
                        record_count = excluded.record_count,
                        updated_at = excluded.updated_at
                    """,
                    (corpus_hash, source_name, len(records), now, now),
                )
            conn.execute(
                "DELETE FROM epd_records WHERE corpus_hash = ?",
                (corpus_hash,),
            )
            conn.executemany(
                """
                INSERT INTO epd_records (
                    corpus_hash, epd_id, name, material_class, tier_type,
                    declared_unit, gwp_total, valid_until, country, source,
                    record_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        corpus_hash,
                        record["epd_id"],
                        record["name"],
                        record["material_class"],
                        record["tier_type"],
                        record["declared_unit"],
                        record["gwp_total"],
                        record["valid_until"],
                        record.get("country", "AU"),
                        record.get("source", ""),
                        json.dumps(record, ensure_ascii=False, allow_nan=False),
                    )
                    for record in records
                ],
            )
            if workspace_id is not None:
                insert_ignore = "INSERT IGNORE" if conn.is_mysql else "INSERT OR IGNORE"
                conn.execute(
                    f"""
                    {insert_ignore} INTO workspace_epd_corpora (
                        workspace_id, corpus_hash
                    ) VALUES (?, ?)
                    """,
                    (workspace_id, corpus_hash),
                )
                conn.execute(
                    "UPDATE gui_workspaces SET updated_at = ? WHERE workspace_id = ?",
                    (now, workspace_id),
                )
        return corpus_hash

    def save_epd_record(
        self,
        record: dict[str, Any],
        *,
        corpus_hash: str = "live",
        source_name: str = "Live ÖKOBAUDAT + EPD Australasia",
        workspace_id: str | None = None,
    ) -> None:
        """Upsert a single EPD record immediately without waiting for the full corpus."""
        now = self._now()
        with self._connection() as conn:
            if conn.is_mysql:
                conn.execute(
                    """
                    INSERT INTO epd_corpora (
                        corpus_hash, source_name, corpus_json, record_count,
                        created_at, updated_at
                    ) VALUES (?, ?, '', 0, ?, ?)
                    ON DUPLICATE KEY UPDATE
                        source_name = VALUES(source_name),
                        corpus_json = '',
                        updated_at = VALUES(updated_at)
                    """,
                    (corpus_hash, source_name, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO epd_records (
                        corpus_hash, epd_id, name, material_class, tier_type,
                        declared_unit, gwp_total, valid_until, country, source,
                        record_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON DUPLICATE KEY UPDATE
                        name = VALUES(name),
                        material_class = VALUES(material_class),
                        tier_type = VALUES(tier_type),
                        declared_unit = VALUES(declared_unit),
                        gwp_total = VALUES(gwp_total),
                        valid_until = VALUES(valid_until),
                        country = VALUES(country),
                        source = VALUES(source),
                        record_json = VALUES(record_json)
                    """,
                    (
                        corpus_hash,
                        record["epd_id"],
                        record["name"],
                        record["material_class"],
                        record["tier_type"],
                        record["declared_unit"],
                        record["gwp_total"],
                        record["valid_until"],
                        record.get("country", "AU"),
                        record.get("source", ""),
                        json.dumps(record, ensure_ascii=False, allow_nan=False),
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO epd_corpora (
                        corpus_hash, source_name, corpus_json, record_count,
                        created_at, updated_at
                    ) VALUES (?, ?, '', 0, ?, ?)
                    ON CONFLICT(corpus_hash) DO UPDATE SET
                        source_name = excluded.source_name,
                        corpus_json = '',
                        updated_at = excluded.updated_at
                    """,
                    (corpus_hash, source_name, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO epd_records (
                        corpus_hash, epd_id, name, material_class, tier_type,
                        declared_unit, gwp_total, valid_until, country, source,
                        record_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(corpus_hash, epd_id) DO UPDATE SET
                        name = excluded.name,
                        material_class = excluded.material_class,
                        tier_type = excluded.tier_type,
                        declared_unit = excluded.declared_unit,
                        gwp_total = excluded.gwp_total,
                        valid_until = excluded.valid_until,
                        country = excluded.country,
                        source = excluded.source,
                        record_json = excluded.record_json
                    """,
                    (
                        corpus_hash,
                        record["epd_id"],
                        record["name"],
                        record["material_class"],
                        record["tier_type"],
                        record["declared_unit"],
                        record["gwp_total"],
                        record["valid_until"],
                        record.get("country", "AU"),
                        record.get("source", ""),
                        json.dumps(record, ensure_ascii=False, allow_nan=False),
                    ),
                )
            conn.execute(
                """
                UPDATE epd_corpora
                SET record_count = (
                    SELECT COUNT(*) FROM epd_records WHERE corpus_hash = ?
                ),
                updated_at = ?
                WHERE corpus_hash = ?
                """,
                (corpus_hash, now, corpus_hash),
            )
            if workspace_id is not None:
                insert_ignore = "INSERT IGNORE" if conn.is_mysql else "INSERT OR IGNORE"
                conn.execute(
                    f"""
                    {insert_ignore} INTO workspace_epd_corpora (
                        workspace_id, corpus_hash
                    ) VALUES (?, ?)
                    """,
                    (workspace_id, corpus_hash),
                )

    def list_epd_records(self, corpus_hash: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT record_json
                FROM epd_records
                WHERE corpus_hash = ?
                ORDER BY epd_id
                """,
                (corpus_hash,),
            ).fetchall()
        return [json.loads(row["record_json"]) for row in rows]

    def get_epd_record(
        self, corpus_hash: str, epd_id: str
    ) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT record_json
                FROM epd_records
                WHERE corpus_hash = ? AND epd_id = ?
                """,
                (corpus_hash, epd_id),
            ).fetchone()
        return json.loads(row["record_json"]) if row is not None else None

    def delete_epd_record(self, corpus_hash: str, epd_id: str) -> bool:
        now = self._now()
        with self._connection() as conn:
            cur = conn.execute(
                """
                DELETE FROM epd_records
                WHERE corpus_hash = ? AND epd_id = ?
                """,
                (corpus_hash, epd_id),
            )
            if cur.rowcount == 0:
                return False
            conn.execute(
                """
                UPDATE epd_corpora
                SET record_count = (
                    SELECT COUNT(*) FROM epd_records WHERE corpus_hash = ?
                ),
                updated_at = ?
                WHERE corpus_hash = ?
                """,
                (corpus_hash, now, corpus_hash),
            )
            return True

    def list_epd_corpora(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT c.corpus_hash, c.source_name, c.record_count,
                       c.created_at, c.updated_at
                FROM epd_corpora c
                ORDER BY c.updated_at DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def start_run(self, workspace_id: str, run_id: str) -> None:
        now = self._now()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO gui_runs (
                    workspace_id, run_id, started_at, status
                ) VALUES (?, ?, ?, 'running')
                """,
                (workspace_id, run_id, now),
            )
            conn.execute(
                """
                UPDATE gui_workspaces
                SET current_run_id = ?, updated_at = ?
                WHERE workspace_id = ?
                """,
                (run_id, now, workspace_id),
            )

    def append_event(
        self, workspace_id: str, run_id: str, event: dict[str, Any]
    ) -> None:
        payload = json.dumps(event, ensure_ascii=False, allow_nan=False)
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(MAX(sequence), 0) + 1 AS next_sequence
                FROM gui_execution_events
                WHERE workspace_id = ? AND run_id = ?
                """,
                (workspace_id, run_id),
            ).fetchone()
            conn.execute(
                """
                INSERT INTO gui_execution_events (
                    workspace_id, run_id, sequence, event_json
                ) VALUES (?, ?, ?, ?)
                """,
                (workspace_id, run_id, row["next_sequence"], payload),
            )
            conn.execute(
                "UPDATE gui_workspaces SET updated_at = ? WHERE workspace_id = ?",
                (self._now(), workspace_id),
            )

    def save_review_state(
        self,
        workspace_id: str,
        *,
        pending: dict[str, dict[str, Any]],
        answers: dict[str, dict[str, Any]],
        approved_proxy_targets: set[str],
    ) -> None:
        rows = [
            (workspace_id, key, "pending", json.dumps(value, ensure_ascii=False))
            for key, value in pending.items()
        ]
        rows.extend(
            (workspace_id, key, "answer", json.dumps(value, ensure_ascii=False))
            for key, value in answers.items()
        )
        with self._connection() as conn:
            conn.execute(
                "DELETE FROM gui_review_state WHERE workspace_id = ?",
                (workspace_id,),
            )
            conn.executemany(
                """
                INSERT INTO gui_review_state (
                    workspace_id, review_key, state_type, payload_json
                ) VALUES (?, ?, ?, ?)
                """,
                rows,
            )
            conn.execute(
                """
                UPDATE gui_workspaces
                SET approved_proxy_targets_json = ?, updated_at = ?
                WHERE workspace_id = ?
                """,
                (
                    json.dumps(sorted(approved_proxy_targets)),
                    self._now(),
                    workspace_id,
                ),
            )

    def finish_run(
        self,
        workspace_id: str,
        run_id: str,
        *,
        status: str,
        summary_json: str | None = None,
        error_text: str | None = None,
    ) -> None:
        now = self._now()
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE gui_runs
                SET completed_at = ?, status = ?, summary_json = ?, error_text = ?
                WHERE workspace_id = ? AND run_id = ?
                """,
                (now, status, summary_json, error_text, workspace_id, run_id),
            )
            conn.execute(
                "UPDATE gui_workspaces SET updated_at = ? WHERE workspace_id = ?",
                (now, workspace_id),
            )

    def load_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM gui_workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
            if row is None:
                return None
            state_rows = conn.execute(
                """
                SELECT review_key, state_type, payload_json
                FROM gui_review_state
                WHERE workspace_id = ?
                """,
                (workspace_id,),
            ).fetchall()
            run = None
            events: list[dict[str, Any]] = []
            if row["current_run_id"]:
                run = conn.execute(
                    """
                    SELECT * FROM gui_runs
                    WHERE workspace_id = ? AND run_id = ?
                    """,
                    (workspace_id, row["current_run_id"]),
                ).fetchone()
                events = self._load_events(
                    conn, workspace_id, row["current_run_id"]
                )
        pending = {
            item["review_key"]: json.loads(item["payload_json"])
            for item in state_rows
            if item["state_type"] == "pending"
        }
        answers = {
            item["review_key"]: json.loads(item["payload_json"])
            for item in state_rows
            if item["state_type"] == "answer"
        }
        return {
            **dict(row),
            "summary_json": run["summary_json"] if run else None,
            "last_error": run["error_text"] if run else None,
            "run_status": run["status"] if run else None,
            "pending_reviews": pending,
            "review_answers": answers,
            "approved_proxy_targets": set(
                json.loads(row["approved_proxy_targets_json"] or "[]")
            ),
            "execution_events": events,
        }

    @staticmethod
    def _load_events(
        conn: DBConnection, workspace_id: str, run_id: str
    ) -> list[dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT event_json FROM gui_execution_events
            WHERE workspace_id = ? AND run_id = ?
            ORDER BY sequence
            """,
            (workspace_id, run_id),
        ).fetchall()
        return [json.loads(row["event_json"]) for row in rows]

    def list_runs(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT run_id, started_at, completed_at, status, summary_json
                FROM gui_runs
                WHERE workspace_id = ?
                ORDER BY started_at DESC
                """,
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def load_run(self, workspace_id: str, run_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM gui_runs
                WHERE workspace_id = ? AND run_id = ?
                """,
                (workspace_id, run_id),
            ).fetchone()
            if row is None:
                return None
            events = self._load_events(conn, workspace_id, run_id)
        return {**dict(row), "events": events}
