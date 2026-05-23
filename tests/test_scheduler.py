import pytest
from src.orchestrator.scheduler import TaskScheduler


class TestTaskScheduler:
    def setup_method(self):
        self.scheduler = TaskScheduler()

    def test_enqueue_task(self):
        task_id = self.scheduler.enqueue({"type": "test", "payload": {}})
        assert task_id is not None

    def test_dequeue_task(self):
        self.scheduler.enqueue({"type": "test", "payload": {"data": 1}})
        import asyncio
        task = asyncio.run(self.scheduler.dequeue())
        assert task is not None
        assert task["type"] == "test"

    def test_enqueue_multiple_priorities(self):
        self.scheduler.enqueue({"type": "low"}, priority=1)
        self.scheduler.enqueue({"type": "high"}, priority=10)
        import asyncio
        task = asyncio.run(self.scheduler.dequeue())
        assert task["type"] == "high"

    def test_complete_task(self):
        self.scheduler.enqueue({"type": "test"})
        import asyncio
        task = asyncio.run(self.scheduler.dequeue())
        assert self.scheduler.complete(task["id"])

    def test_fail_task_with_retry(self):
        self.scheduler.enqueue({"type": "test"})
        import asyncio
        task = asyncio.run(self.scheduler.dequeue())
        assert self.scheduler.fail(task["id"])

    def test_schedule_uses_monotonic_time(self):
        """Verify scheduled deadlines use monotonic clock so system
        clock adjustments (NTP, DST) don't affect heartbeat timing."""
        import asyncio
        import time
        task_id = self.scheduler.schedule({"type": "monotonic-test"}, delay=10.0)
        now = time.monotonic()
        scheduled_time = self.scheduler._scheduled[task_id]
        assert scheduled_time > now, "Scheduled time should be in the future"
        diff = scheduled_time - now
        assert 8.0 <= diff <= 12.0, f"Expected ~10s offset, got {diff:.1f}s"

