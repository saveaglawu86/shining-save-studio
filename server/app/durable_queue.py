"""SQLite-backed durable queue with visibility leases.

The queue stores executable payloads separately from coordinator job metadata.
A worker crash leaves a lease that can be reclaimed after expiry. This is a
single-host durability layer, not a distributed/multi-replica queue.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _now():
    return datetime.now(timezone.utc)


def _stamp(value=None):
    return (value or _now()).isoformat()


class DurableQueue:
    def __init__(self, db_path):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS durable_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL UNIQUE,
                    workflow TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    available_at TEXT NOT NULL,
                    lease_owner TEXT,
                    lease_until TEXT,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS idx_durable_queue_ready ON durable_queue(status, available_at, id)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_durable_queue_lease ON durable_queue(status, lease_until)")

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def enqueue(self, job_id, workflow, payload, max_attempts=3):
        if not job_id or not workflow:
            raise ValueError("job_id and workflow are required")
        stamp = _stamp()
        with self._connect() as db:
            db.execute("""
                INSERT OR IGNORE INTO durable_queue
                (job_id, workflow, payload_json, max_attempts, available_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (job_id, workflow, json.dumps(payload or {}, ensure_ascii=False),
                  max(1, int(max_attempts)), stamp, stamp, stamp))
            row = db.execute("SELECT * FROM durable_queue WHERE job_id=?", (job_id,)).fetchone()
            return self._row(row)

    def claim(self, worker_id=None, lease_seconds=300):
        worker_id = worker_id or "worker-" + uuid.uuid4().hex[:12]
        now = _now()
        lease_until = now + timedelta(seconds=max(5, int(lease_seconds)))
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # Expired work is made available again, or permanently failed once
            # its configured attempt budget has been exhausted.
            db.execute("""
                UPDATE durable_queue
                SET status=CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                    lease_owner=NULL, lease_until=NULL,
                    available_at=?, updated_at=?
                WHERE status='running' AND lease_until < ?
            """, (_stamp(now), _stamp(now), _stamp(now)))
            row = db.execute("""
                SELECT * FROM durable_queue
                WHERE status='queued' AND available_at <= ?
                ORDER BY id LIMIT 1
            """, (_stamp(now),)).fetchone()
            if row is None:
                db.commit()
                return None
            db.execute("""
                UPDATE durable_queue
                SET status='running', attempts=attempts+1, lease_owner=?,
                    lease_until=?, updated_at=?
                WHERE id=? AND status='queued'
            """, (worker_id, _stamp(lease_until), _stamp(now), row["id"]))
            claimed = db.execute("SELECT * FROM durable_queue WHERE id=?", (row["id"],)).fetchone()
            db.commit()
            return self._row(claimed)

    def heartbeat(self, job_id, worker_id, lease_seconds=300):
        now = _now()
        until = now + timedelta(seconds=max(5, int(lease_seconds)))
        with self._connect() as db:
            cur = db.execute("""
                UPDATE durable_queue SET lease_until=?, updated_at=?
                WHERE job_id=? AND status='running' AND lease_owner=?
            """, (_stamp(until), _stamp(now), job_id, worker_id))
            return cur.rowcount == 1

    def acknowledge(self, job_id, worker_id):
        with self._connect() as db:
            cur = db.execute("""
                UPDATE durable_queue SET status='completed', lease_owner=NULL,
                    lease_until=NULL, updated_at=?
                WHERE job_id=? AND status='running' AND lease_owner=?
            """, (_stamp(), job_id, worker_id))
            return cur.rowcount == 1

    def reject(self, job_id, worker_id, error, retry_delay_seconds=0):
        now = _now()
        with self._connect() as db:
            row = db.execute("SELECT * FROM durable_queue WHERE job_id=?", (job_id,)).fetchone()
            if row is None or row["status"] != "running" or row["lease_owner"] != worker_id:
                return False
            retry = row["attempts"] < row["max_attempts"]
            available = now + timedelta(seconds=max(0, int(retry_delay_seconds)))
            db.execute("""
                UPDATE durable_queue SET status=?, available_at=?, lease_owner=NULL,
                    lease_until=NULL, last_error=?, updated_at=? WHERE job_id=?
            """, ("queued" if retry else "failed", _stamp(available), str(error)[:2000],
                  _stamp(now), job_id))
            return True

    def get(self, job_id):
        with self._connect() as db:
            row = db.execute("SELECT * FROM durable_queue WHERE job_id=?", (job_id,)).fetchone()
            return self._row(row) if row else None

    @staticmethod
    def _row(row):
        if row is None:
            return None
        result = dict(row)
        result["payload"] = json.loads(result.pop("payload_json"))
        return result
