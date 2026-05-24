import asyncio
import pytest
from src.agent.executor import AgentExecutor


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
class TestAgentExecutorBounds:
    async def mock_handler(self, agent_id: str, task: dict):
        await asyncio.sleep(0.005)
        return f"result-{task['id']}"

    async def test_max_results_pruning(self):
        # Set max_results = 2
        executor = AgentExecutor(max_results=2)
        
        # Submit 3 tasks sequentially
        id1 = await executor.execute("agent-1", {"id": "task-1"}, self.mock_handler)
        id2 = await executor.execute("agent-1", {"id": "task-2"}, self.mock_handler)
        id3 = await executor.execute("agent-1", {"id": "task-3"}, self.mock_handler)

        # Check results
        # The oldest one (id1) must be pruned
        assert executor.get_result(id1) is None
        assert executor.get_result(id2)["result"] == "result-task-2"
        assert executor.get_result(id3)["result"] == "result-task-3"

    async def test_ttl_expiration(self):
        # Set TTL = 0.05 seconds
        executor = AgentExecutor(ttl=0.05)
        
        # Submit 1 task
        id1 = await executor.execute("agent-1", {"id": "task-1"}, self.mock_handler)
        
        # Retrieve immediately should succeed
        assert executor.get_result(id1)["result"] == "result-task-1"
        
        # Wait 0.1s (greater than TTL)
        await asyncio.sleep(0.1)
        
        # Retrieve again should return None (expired)
        assert executor.get_result(id1) is None
