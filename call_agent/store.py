from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class CallStore:
    """Thread-safe SQLite store for call logs, transcripts, and summaries."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS calls (
                    call_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    caller_number TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    language_code TEXT,
                    transcript_json TEXT NOT NULL,
                    summary_json TEXT,
                    notified_channels TEXT
                )
                """
            )
            conn.commit()

    def create_call(
        self,
        call_id: str,
        provider: str,
        caller_number: str,
        language_code: str,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO calls (
                    call_id, provider, caller_number, started_at, language_code, transcript_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (call_id, provider, caller_number, _utc_now_iso(), language_code, "[]"),
            )
            conn.commit()

    def append_turn(
        self,
        call_id: str,
        role: str,
        text: str,
        language_code: str | None = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT transcript_json FROM calls WHERE call_id = ?",
                (call_id,),
            ).fetchone()
            if row is None:
                return
            transcript = json.loads(row["transcript_json"] or "[]")
            transcript.append({"role": role, "text": text, "at": _utc_now_iso()})
            if language_code:
                conn.execute(
                    "UPDATE calls SET transcript_json = ?, language_code = ? WHERE call_id = ?",
                    (json.dumps(transcript, ensure_ascii=False), language_code, call_id),
                )
            else:
                conn.execute(
                    "UPDATE calls SET transcript_json = ? WHERE call_id = ?",
                    (json.dumps(transcript, ensure_ascii=False), call_id),
                )
            conn.commit()

    def finalize_call(
        self,
        call_id: str,
        summary: dict[str, Any],
        notified_channels: list[str],
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE calls
                SET ended_at = ?, summary_json = ?, notified_channels = ?
                WHERE call_id = ?
                """,
                (
                    _utc_now_iso(),
                    json.dumps(summary, ensure_ascii=False),
                    json.dumps(notified_channels),
                    call_id,
                ),
            )
            conn.commit()

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "call_id": row["call_id"],
            "provider": row["provider"],
            "caller_number": row["caller_number"],
            "started_at": row["started_at"],
            "ended_at": row["ended_at"],
            "language_code": row["language_code"],
            "transcript": json.loads(row["transcript_json"] or "[]"),
            "summary": json.loads(row["summary_json"]) if row["summary_json"] else None,
            "notified_channels": (
                json.loads(row["notified_channels"]) if row["notified_channels"] else []
            ),
        }

    def get_call(self, call_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM calls WHERE call_id = ?", (call_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def list_calls(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM calls ORDER BY started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]
