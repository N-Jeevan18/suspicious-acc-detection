import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Optional

from config import DATABASE_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_conn():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analysis_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                source_filename TEXT,
                row_count INTEGER,
                anomaly_count INTEGER,
                contamination REAL,
                params_json TEXT,
                results_json TEXT NOT NULL
            )
            """
        )


def insert_run(
    *,
    source_filename: Optional[str],
    row_count: int,
    anomaly_count: int,
    contamination: float,
    params: dict[str, Any],
    results: list[dict[str, Any]],
) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO analysis_runs
            (created_at, source_filename, row_count, anomaly_count, contamination, params_json, results_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _utc_now(),
                source_filename,
                row_count,
                anomaly_count,
                contamination,
                json.dumps(params),
                json.dumps(results),
            ),
        )
        return int(cur.lastrowid)


def get_latest_run() -> Optional[dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT id, created_at, source_filename, row_count, anomaly_count, contamination, params_json, results_json
            FROM analysis_runs
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "source_filename": row["source_filename"],
        "row_count": row["row_count"],
        "anomaly_count": row["anomaly_count"],
        "contamination": row["contamination"],
        "params": json.loads(row["params_json"] or "{}"),
        "results": json.loads(row["results_json"]),
    }


def get_run_by_id(run_id: int) -> Optional[dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT id, created_at, source_filename, row_count, anomaly_count, contamination, params_json, results_json
            FROM analysis_runs
            WHERE id = ?
            """,
            (run_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "source_filename": row["source_filename"],
        "row_count": row["row_count"],
        "anomaly_count": row["anomaly_count"],
        "contamination": row["contamination"],
        "params": json.loads(row["params_json"] or "{}"),
        "results": json.loads(row["results_json"]),
    }


def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, created_at, source_filename, row_count, anomaly_count, contamination
            FROM analysis_runs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
