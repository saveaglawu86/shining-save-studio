"""SQLite-backed leased worker for restart-recoverable production jobs.

This is a single-host queue using the same persistent SQLite database as the
coordinator. It is not a substitute for PostgreSQL/Redis in a multi-host setup.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone


def _stamp(value=None):
    return (value or datetime.now(timezone.utc)).isoformat()


class DurableWorker:
    def __init__(self, coordinator, handler, poll_seconds=2, lease_seconds=180):
        self.coordinator = coordinator
        self.handler = handler
        self.poll_seconds = max(1, int(poll_seconds))
        self.lease_seconds = max(30, int(lease_seconds))
        self.worker_id = "worker_" + uuid.uuid4().hex[:16]
        self._stop = threading.Event()
        self._thread = None
        self._active_job = None

        with self.coordinator._db() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS worker_leases (
                    job_id TEXT PRIMARY KEY REFERENCES production_jobs(id) ON DELETE CASCADE,
                    worker_id TEXT NOT NULL,
                    heartbeat_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_worker_lease_expiry ON worker_leases(expires_at)")

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._recover_expired()
        self._thread = threading.Thread(target=self._run, name="studio-durable-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout=10):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=timeout)

    def _expiry(self):
        return _stamp(datetime.now(timezone.utc) + timedelta(seconds=self.lease_seconds))

    def _recover_expired(self):
        """Requeue jobs whose worker disappeared or whose lease expired."""
        now = _stamp()
        with self.coordinator._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("""
                SELECT j.id, j.attempt, j.stage
                FROM production_jobs j
                LEFT JOIN worker_leases l ON l.job_id = j.id
                WHERE j.status = 'running'
                  AND (l.job_id IS NULL OR l.expires_at < ?)
            """, (now,)).fetchall()
            for row in rows:
                conn.execute("""
                    UPDATE production_jobs
                    SET status='queued', stage='queued', message='Recovered after worker interruption',
                        attempt=attempt+1, error=NULL, updated_at=?
                    WHERE id=? AND status='running'
                """, (now, row["id"]))
                conn.execute("DELETE FROM worker_leases WHERE job_id=?", (row["id"],))
                self.coordinator._event(
                    conn, row["id"], "recovered", "queued",
                    "Recovered after worker interruption",
                    {"previous_stage": row["stage"], "attempt": row["attempt"] + 1},
                )

    def _claim(self):
        now = _stamp()
        with self.coordinator._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""
                SELECT * FROM production_jobs
                WHERE status='queued'
                ORDER BY created_at ASC
                LIMIT 1
            """).fetchone()
            if not row:
                return None
            updated = conn.execute("""
                UPDATE production_jobs
                SET status='running', stage='starting', message='Worker claimed production',
                    updated_at=?
                WHERE id=? AND status='queued'
            """, (now, row["id"]))
            if updated.rowcount != 1:
                return None
            conn.execute("""
                INSERT INTO worker_leases(job_id,worker_id,heartbeat_at,expires_at)
                VALUES(?,?,?,?)
                ON CONFLICT(job_id) DO UPDATE SET
                    worker_id=excluded.worker_id,
                    heartbeat_at=excluded.heartbeat_at,
                    expires_at=excluded.expires_at
            """, (row["id"], self.worker_id, now, self._expiry()))
            self.coordinator._event(
                conn, row["id"], "worker_claimed", "starting",
                "Worker claimed production", {"worker_id": self.worker_id},
            )
            claimed = conn.execute("SELECT * FROM production_jobs WHERE id=?", (row["id"],)).fetchone()
            return self.coordinator._job_row(claimed)

    def _heartbeat(self, job_id):
        now = _stamp()
        with self.coordinator._db() as conn:
            conn.execute("""
                UPDATE worker_leases SET heartbeat_at=?, expires_at=?
                WHERE job_id=? AND worker_id=?
            """, (now, self._expiry(), job_id, self.worker_id))

    def _release(self, job_id):
        with self.coordinator._db() as conn:
            conn.execute("DELETE FROM worker_leases WHERE job_id=? AND worker_id=?", (job_id, self.worker_id))

    def _execute(self, job):
        job_id = job["id"]
        self._active_job = job_id
        heartbeat_stop = threading.Event()

        def keep_lease():
            while not heartbeat_stop.wait(max(5, self.lease_seconds // 3)):
                try:
                    self._heartbeat(job_id)
                except Exception:
                    # The lease will expire and be recovered if storage is unavailable.
                    pass

        heartbeat_thread = threading.Thread(target=keep_lease, name=f"lease-{job_id}", daemon=True)
        heartbeat_thread.start()
        try:
            if job["workflow"] != "topic_to_documentary":
                self.coordinator.update_job(
                    job_id, status="failed", stage="failed",
                    message="No worker is registered for this workflow",
                    error=f"Unsupported workflow: {job['workflow']}",
                )
                return
            topic = str(job["inputs"].get("topic", "")).strip()
            if len(topic) < 2:
                self.coordinator.update_job(
                    job_id, status="failed", stage="failed",
                    message="Production input is missing", error="inputs.topic is required",
                )
                return
            self.handler(job_id, topic)
        except Exception as exc:
            try:
                current = self.coordinator.get_job(job_id)
                if current["status"] in ("running", "queued"):
                    self.coordinator.update_job(
                        job_id, status="failed", stage="failed",
                        message="Worker stopped after an unhandled error", error=str(exc),
                    )
            except Exception:
                # If the database itself is unavailable, lease expiry will recover the job.
                pass
        finally:
            heartbeat_stop.set()
            heartbeat_thread.join(timeout=2)
            self._release(job_id)
            self._active_job = None

    def _run(self):
        while not self._stop.is_set():
            try:
                self._recover_expired()
                job = self._claim()
                if job:
                    self._execute(job)
                    continue
            except Exception:
                # Keep the service alive; the persisted job remains recoverable.
                pass
            self._stop.wait(self.poll_seconds)
