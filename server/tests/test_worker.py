import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.coordinator import ProductionCoordinator
from app.worker import DurableWorker


class WorkerLeaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "studio.sqlite3"
        self.coordinator = ProductionCoordinator(self.db)
        self.project = self.coordinator.create_project("Worker recovery test")
        self.job, _ = self.coordinator.create_job(
            self.project["id"], "topic_to_documentary", {"topic": "Tropical wetlands"}
        )
        self.worker = DurableWorker(self.coordinator, lambda job_id, topic: None,
                                   poll_seconds=1, lease_seconds=30)

    def tearDown(self):
        self.worker.stop()
        self.tmp.cleanup()

    def test_claim_moves_queued_job_to_running_and_creates_lease(self):
        claimed = self.worker._claim()
        self.assertEqual(claimed["id"], self.job["id"])
        saved = self.coordinator.get_job(self.job["id"])
        self.assertEqual(saved["status"], "running")
        with self.coordinator._db() as conn:
            lease = conn.execute(
                "SELECT worker_id, expires_at FROM worker_leases WHERE job_id=?",
                (self.job["id"],),
            ).fetchone()
        self.assertEqual(lease["worker_id"], self.worker.worker_id)
        self.assertTrue(lease["expires_at"])

    def test_expired_or_missing_lease_requeues_interrupted_job(self):
        self.worker._claim()
        expired = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
        with self.coordinator._db() as conn:
            conn.execute(
                "UPDATE worker_leases SET expires_at=? WHERE job_id=?",
                (expired, self.job["id"]),
            )
        self.worker._recover_expired()
        saved = self.coordinator.get_job(self.job["id"])
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(saved["attempt"], 2)
        self.assertEqual(saved["events"][-1]["event_type"], "recovered")

    def test_running_job_without_lease_is_recovered_after_process_restart(self):
        self.worker._claim()
        with self.coordinator._db() as conn:
            conn.execute("DELETE FROM worker_leases WHERE job_id=?", (self.job["id"],))
        restarted = DurableWorker(self.coordinator, lambda job_id, topic: None)
        restarted._recover_expired()
        self.assertEqual(self.coordinator.get_job(self.job["id"])["status"], "queued")
        restarted.stop()


if __name__ == "__main__":
    unittest.main()
