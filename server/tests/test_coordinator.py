import tempfile, unittest
from pathlib import Path
from app.coordinator import ProductionCoordinator, CoordinatorError

class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.c=ProductionCoordinator(Path(self.tmp.name)/"studio.sqlite3")
        self.project=self.c.create_project("Tropical Coastlines","faceless","protect_the_tropics",{"topic":"coast erosion"})
    def tearDown(self): self.tmp.cleanup()
    def test_project_and_job_persist_across_coordinator_restart(self):
        job,created=self.c.create_job(self.project["id"],"topic_to_documentary",{"topic":"coast erosion"},idempotency_key="request-1")
        self.assertTrue(created)
        self.c.update_job(job["id"],status="running",stage="research",progress=15,message="Researching")
        restarted=ProductionCoordinator(Path(self.tmp.name)/"studio.sqlite3")
        saved=restarted.get_job(job["id"])
        self.assertEqual(saved["status"],"running")
        self.assertEqual(saved["events"][-1]["stage"],"research")
        self.assertEqual(restarted.get_project(self.project["id"])["pillar"],"protect_the_tropics")
    def test_idempotency_returns_existing_job(self):
        first,created=self.c.create_job(self.project["id"],"topic_to_documentary",idempotency_key="same")
        second,created_again=self.c.create_job(self.project["id"],"topic_to_documentary",idempotency_key="same")
        self.assertTrue(created); self.assertFalse(created_again)
        self.assertEqual(first["id"],second["id"])
    def test_invalid_transitions_are_rejected(self):
        job,_=self.c.create_job(self.project["id"],"topic_to_documentary")
        with self.assertRaises(CoordinatorError):
            self.c.update_job(job["id"],status="completed")
    def test_retry_increments_attempt_and_preserves_event_history(self):
        job,_=self.c.create_job(self.project["id"],"topic_to_documentary")
        self.c.update_job(job["id"],status="running")
        self.c.update_job(job["id"],status="failed",error="temporary")
        retried=self.c.retry_job(job["id"])
        self.assertEqual(retried["attempt"],2)
        self.assertEqual(retried["status"],"queued")
        self.assertGreaterEqual(len(retried["events"]),4)
    def test_rejects_invalid_project_metadata(self):
        with self.assertRaises(CoordinatorError):
            self.c.create_project("Bad","spaceship","protect_the_tropics")
if __name__=="__main__": unittest.main()
