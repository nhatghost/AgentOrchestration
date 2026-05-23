import asyncio
import pytest
import time
from src.agent.executor import AgentExecutor


@pytest.fixture
def anyio_backend():
    return 'asyncio'


class TestAgentExecutorBounding:
    @pytest.mark.anyio
    async def test_input_validation(self):
        with pytest.raises(ValueError):
            AgentExecutor(max_results=0)
        with pytest.raises(ValueError):
            AgentExecutor(max_results=-5)
        with pytest.raises(ValueError):
            AgentExecutor(result_ttl_seconds=0)
        with pytest.raises(ValueError):
            AgentExecutor(result_ttl_seconds=-1.5)

    @pytest.mark.anyio
    async def test_fifo_eviction(self):
        # Setup executor with a maximum size of 3 results
        executor = AgentExecutor(max_results=3)

        async def mock_handler(agent_id, task):
            return f"res_{task['id']}"

        # Execute 5 tasks sequentially to trigger FIFO evictions
        exec_ids = []
        for i in range(5):
            eid = await executor.execute("agent-1", {"id": f"task-{i}"}, mock_handler)
            exec_ids.append(eid)
            # Add a micro sleep to ensure unique timestamps for deterministic ordering
            await asyncio.sleep(0.01)

        # The oldest 2 results (task-0, task-1) must be evicted
        assert executor.get_result(exec_ids[0]) is None
        assert executor.get_result(exec_ids[1]) is None

        # The newest 3 results must be retained
        assert executor.get_result(exec_ids[2]) is not None
        assert executor.get_result(exec_ids[3]) is not None
        assert executor.get_result(exec_ids[4]) is not None

        assert executor.get_result(exec_ids[2])["result"] == "res_task-2"
        assert executor.get_result(exec_ids[4])["result"] == "res_task-4"

    @pytest.mark.anyio
    async def test_ttl_eviction(self):
        # Setup executor with a results TTL of 0.05 seconds
        executor = AgentExecutor(result_ttl_seconds=0.05)

        async def mock_handler(agent_id, task):
            return "data"

        eid = await executor.execute("agent-1", {"id": "task-1"}, mock_handler)

        # Immediate check should succeed
        assert executor.get_result(eid) is not None
        assert executor.get_result(eid)["result"] == "data"

        # Wait longer than the TTL
        await asyncio.sleep(0.08)

        # Result must be evicted
        assert executor.get_result(eid) is None
