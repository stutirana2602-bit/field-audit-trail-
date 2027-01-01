from __future__ import annotations

import hashlib
from contextlib import closing
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from .diff import generate_field_diff


class IdempotencyConflict(Exception):
    """Same idempotency key was used for a different logical operation."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class AuditEvent:
    record_type: str
    record_id: str
    sequence: int
    idempotency_key: str
    changes: dict
    previous_hash: Optional[str]
    event_hash: str
    created_at: str


@dataclass(frozen=True)
class VerificationReport:
    valid: bool
    checked_events: int
    failing_sequence: Optional[int] = None
    reason: Optional[str] = None


class AuditLog:
    """Append-only per-record SHA-256 audit chains stored in SQLite."""

    def __init__(self, database: str | Path = "audit.db"):
        self.database = str(database)
        self._initialize()

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout = 30000")
        return db

    def _initialize(self):
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    record_type TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    changes_json TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    previous_hash TEXT,
                    event_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(record_type, record_id, sequence)
                )
            """)
            db.execute("""CREATE INDEX IF NOT EXISTS idx_audit_record
                          ON audit_events(record_type, record_id, sequence)""")

    @staticmethod
    def _hash_event(record_type, record_id, sequence, key, changes, previous_hash, created_at):
        payload = {
            "record_type": record_type, "record_id": record_id, "sequence": sequence,
            "idempotency_key": key, "changes": changes,
            "previous_hash": previous_hash, "created_at": created_at,
        }
        return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()

    @staticmethod
    def _request_hash(record_type, record_id, changes):
        payload = {"record_type": record_type, "record_id": record_id, "changes": changes}
        return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()

    @staticmethod
    def _event(row):
        return AuditEvent(
            row["record_type"], row["record_id"], row["sequence"], row["idempotency_key"],
            json.loads(row["changes_json"]), row["previous_hash"], row["event_hash"],
            row["created_at"],
        )

    def append_change(self, record_type: str, record_id: str,
                      before: Mapping[str, Any], after: Mapping[str, Any],
                      idempotency_key: str) -> Optional[AuditEvent]:
        if not all(isinstance(v, str) and v.strip()
                   for v in (record_type, record_id, idempotency_key)):
            raise ValueError("record_type, record_id and idempotency_key must be non-empty strings")

        changes = generate_field_diff(before, after)
        if not changes:
            return None
        changes_json = canonical_json(changes)  # validates JSON serializability
        request_hash = self._request_hash(record_type, record_id, changes)

        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT * FROM audit_events WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing:
                if existing["request_hash"] != request_hash:
                    raise IdempotencyConflict("Idempotency key already belongs to a different change")
                db.commit()
                return self._event(existing)

            tail = db.execute(
                """SELECT sequence, event_hash FROM audit_events
                   WHERE record_type = ? AND record_id = ? ORDER BY sequence DESC LIMIT 1""",
                (record_type, record_id),
            ).fetchone()
            sequence = tail["sequence"] + 1 if tail else 1
            previous_hash = tail["event_hash"] if tail else None
            created_at = datetime.now(timezone.utc).isoformat()
            event_hash = self._hash_event(
                record_type, record_id, sequence, idempotency_key,
                changes, previous_hash, created_at,
            )
            db.execute(
                """INSERT INTO audit_events
                   (record_type, record_id, sequence, idempotency_key, changes_json,
                    request_hash, previous_hash, event_hash, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (record_type, record_id, sequence, idempotency_key, changes_json,
                 request_hash, previous_hash, event_hash, created_at),
            )
            row = db.execute(
                "SELECT * FROM audit_events WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            db.commit()
            return self._event(row)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def list_events(self, record_type: str, record_id: str) -> list[AuditEvent]:
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT * FROM audit_events WHERE record_type = ? AND record_id = ?
                   ORDER BY sequence""", (record_type, record_id)
            ).fetchall()
        return [self._event(row) for row in rows]

    def verify(self, record_type: str, record_id: str) -> VerificationReport:
        events = self.list_events(record_type, record_id)
        previous_hash, expected_sequence = None, 1
        for event in events:
            if event.sequence != expected_sequence:
                return VerificationReport(False, expected_sequence - 1,
                                          event.sequence, "sequence gap or reordering")
            if event.previous_hash != previous_hash:
                return VerificationReport(False, expected_sequence - 1,
                                          event.sequence, "previous hash mismatch")
            expected_hash = self._hash_event(
                event.record_type, event.record_id, event.sequence, event.idempotency_key,
                event.changes, event.previous_hash, event.created_at,
            )
            if event.event_hash != expected_hash:
                return VerificationReport(False, expected_sequence - 1,
                                          event.sequence, "event hash mismatch")
            previous_hash = event.event_hash
            expected_sequence += 1
        return VerificationReport(True, len(events))
