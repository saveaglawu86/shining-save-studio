from datetime import datetime, timedelta, timezone

from app.durable_queue import DurableQueue


def test_enqueue_is_idempotent_and_claim_persists(tmp_path):
    path = tmp_path / "queue.sqlite3"
    queue = DurableQueue(path)
    first = queue.enqueue("job-1", "topic_to_documentary", {"topic": "Coastlines"})
    duplicate = queue.enqueue("job-1", "topic_to_documentary", {"topic": "different"})
    assert first["payload"] == {"topic": "Coastlines"}
    assert duplicate["payload"] == {"topic": "Coastlines"}

    claimed = queue.claim("worker-a")
    assert claimed["status"] == "running"
    assert claimed["attempts"] == 1
    assert claimed["lease_owner"] == "worker-a"
    assert queue.claim("worker-b") is None

    restarted = DurableQueue(path)
    assert restarted.get("job-1")["payload"] == {"topic": "Coastlines"}
    assert restarted.acknowledge("job-1", "worker-a") is True
    assert restarted.claim("worker-b") is None


def test_expired_lease_is_reclaimed_after_worker_crash(tmp_path):
    path = tmp_path / "queue.sqlite3"
    queue = DurableQueue(path)
    queue.enqueue("job-2", "topic_to_documentary", {"topic": "Wetlands"})
    first = queue.claim("worker-lost", lease_seconds=5)

    with queue._connect() as db:
        expired = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
        db.execute("UPDATE durable_queue SET lease_until=? WHERE job_id=?", (expired, "job-2"))

    recovered = queue.claim("worker-recovery")
    assert recovered["job_id"] == first["job_id"]
    assert recovered["attempts"] == 2
    assert recovered["lease_owner"] == "worker-recovery"


def test_lease_ownership_and_retry_budget(tmp_path):
    queue = DurableQueue(tmp_path / "queue.sqlite3")
    queue.enqueue("job-3", "topic_to_documentary", {}, max_attempts=2)
    first = queue.claim("worker-a")
    assert queue.heartbeat("job-3", "worker-b") is False
    assert queue.acknowledge("job-3", "worker-b") is False
    assert queue.reject("job-3", "worker-a", "temporary") is True

    second = queue.claim("worker-b")
    assert second["attempts"] == 2
    assert queue.reject("job-3", "worker-b", "still failing") is True
    assert queue.claim("worker-c") is None
    assert queue.get("job-3")["status"] == "failed"
