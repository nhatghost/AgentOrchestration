import pytest
from fastapi.testclient import TestClient
from src.api.routes import router, registry
from fastapi import FastAPI

# Create a local test client
app = FastAPI()
app.include_router(router)
client = TestClient(app)

class TestAgentConfigApi:
    def setup_method(self):
        # Clear registry for each test
        registry._agents.clear()
        registry._index.clear()

    def test_update_agent_config_success(self):
        # Register agent first
        agent_id = registry.register("test-agent", "worker.processor")
        response = client.put(f"/agents/{agent_id}/config", json={"key": "val"})
        assert response.status_code == 200
        assert response.json() == {"status": "updated"}
        assert registry.get(agent_id)["config"] == {"key": "val"}

    def test_update_agent_config_not_found(self):
        response = client.put("/agents/nonexistent-id/config", json={"key": "val"})
        assert response.status_code == 404
        assert response.json()["detail"] == "Agent not found"

    def test_update_agent_config_invalid_type(self):
        agent_id = registry.register("test-agent", "worker.processor")
        response = client.put(f"/agents/{agent_id}/config", json="invalid")
        assert response.status_code == 422

    def test_batch_update_agent_config_success(self):
        id1 = registry.register("agent-1", "worker.processor")
        id2 = registry.register("agent-2", "worker.analyzer")
        updates = [
            {"agent_id": id1, "config": {"x": 1}},
            {"agent_id": id2, "config": {"y": 2}}
        ]
        response = client.put("/agents/config/batch", json=updates)
        assert response.status_code == 200
        assert len(response.json()["updates"]) == 2
        assert registry.get(id1)["config"] == {"x": 1}
        assert registry.get(id2)["config"] == {"y": 2}

    def test_batch_update_agent_config_atomicity_on_failure(self):
        id1 = registry.register("agent-1", "worker.processor")
        updates = [
            {"agent_id": id1, "config": {"x": 1}},
            {"agent_id": "nonexistent-id", "config": {"y": 2}}
        ]
        response = client.put("/agents/config/batch", json=updates)
        assert response.status_code == 404
        assert "Agent not found" in response.json()["detail"]
        
        # Verify atomicity: id1 config must NOT have changed
        assert registry.get(id1)["config"] == {}
