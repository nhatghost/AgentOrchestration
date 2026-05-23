import asyncio
import pytest
from src.agent.executor import AgentExecutor


@pytest.fixture
def anyio_backend():
    return 'asyncio'


class TestAgentExecutor:
    @pytest.mark.anyio
    async def test_execute_success(self):
        executor = AgentExecutor()

        async def mock_handler(agent_id, task):
            return "success_data"

        exec_id = await executor.execute("agent-1", {"id": "task-1"}, mock_handler)
        assert exec_id is not None

        result = executor.get_result(exec_id)
        assert result is not None
        assert result["result"] == "success_data"
        assert result["agent_id"] == "agent-1"
        assert result["task_id"] == "task-1"

    @pytest.mark.anyio
    async def test_execute_failure(self):
        executor = AgentExecutor()

        async def mock_handler(agent_id, task):
            raise ValueError("Something went wrong")

        exec_id = await executor.execute("agent-1", {"id": "task-1"}, mock_handler)
        assert exec_id is not None

        result = executor.get_result(exec_id)
        assert result is not None
        assert "error" in result
        assert "Something went wrong" in result["error"]

    @pytest.mark.anyio
    async def test_execute_cancellation(self):
        executor = AgentExecutor()

        # A handler that sleeps forever to allow cancellation
        async def mock_handler(agent_id, task):
            await asyncio.sleep(100)
            return "never_reached"

        # Start execution in a background task
        exec_task = asyncio.create_task(
            executor.execute("agent-1", {"id": "task-1"}, mock_handler)
        )

        # Give the event loop a tick to start the handler
        await asyncio.sleep(0.01)

        # Retrieve the generated execution ID from the executor's active tasks keys
        active_ids = list(executor._active_tasks.keys())
        assert len(active_ids) == 1
        exec_id = active_ids[0]

        # Cancel the task
        assert executor.cancel(exec_id)

        # Assert that awaiting the execution task raises asyncio.CancelledError
        with pytest.raises(asyncio.CancelledError):
            await exec_task

        # Assert that the cancellation result is recorded correctly in the results
        result = executor.get_result(exec_id)
        assert result is not None
        assert result["status"] == "cancelled"
        assert result["agent_id"] == "agent-1"
        assert result["task_id"] == "task-1"
        assert "cancelled" in result["error"].lower()
