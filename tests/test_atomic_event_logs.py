"""Unit tests for atomic JSONL event log writes and active membership middleware (bounty #2801)."""

import os
import tempfile
import pytest
from src.common.logging import atomic_write


def test_atomic_write_functionality():
    with tempfile.TemporaryDirectory() as tmpdir:
        log_file = os.path.join(tmpdir, "events.jsonl")

        # Test simple write
        atomic_write(log_file, '{"event": "start"}')
        with open(log_file, "r") as f:
            content = f.read()
        assert content == '{"event": "start"}'

        # Test overwrite atomicity
        atomic_write(log_file, '{"event": "update"}')
        with open(log_file, "r") as f:
            content = f.read()
        assert content == '{"event": "update"}'


def test_atomic_write_concurrency():
    import threading
    with tempfile.TemporaryDirectory() as tmpdir:
        log_file = os.path.join(tmpdir, "concurrent_events.jsonl")

        def writer_thread(idx):
            # Rapid concurrent overwrites
            for i in range(50):
                atomic_write(log_file, f'{{"thread": {idx}, "seq": {i}}}')

        threads = [threading.Thread(target=writer_thread, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Verify that the file exists and contains valid formatted json
        assert os.path.exists(log_file)
        with open(log_file, "r") as f:
            content = f.read()
        import json
        data = json.loads(content)
        assert "thread" in data
        assert "seq" in data


def test_require_active_membership_dependency():
    from fastapi import FastAPI, Depends
    from starlette.testclient import TestClient
    from src.api.middleware import require_active_membership

    app = FastAPI()

    @app.get("/api/v2/secure")
    def secure_route(token: str = Depends(require_active_membership)):
        return {"status": "authorized", "token": token}

    client = TestClient(app)

    # Missing auth header -> 401
    res = client.get("/api/v2/secure")
    assert res.status_code == 401
    assert "Missing credentials" in res.json()["detail"]

    # Valid Bearer token -> success
    res2 = client.get("/api/v2/secure", headers={"Authorization": "Bearer test-bounty-token"})
    assert res2.status_code == 200
    assert res2.json() == {"status": "authorized", "token": "test-bounty-token"}
