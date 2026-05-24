import pytest
import asyncio
from src.agent.registry import AgentRegistry, AgentStatus
from src.agent.executor import AgentExecutor


class TestAgentRegistryWorkspaceScope:
    def setup_method(self):
        self.registry = AgentRegistry()

    def test_register_with_workspace(self):
        agent_id = self.registry.register("test-agent", "worker.processor", workspace_id="ws-1")
        agent = self.registry.get(agent_id)
        assert agent["workspace_id"] == "ws-1"

    def test_get_scoped_allowed(self):
        agent_id = self.registry.register("test-agent", "worker.processor", workspace_id="ws-1")
        agent = self.registry.get_scoped(agent_id, "ws-1")
        assert agent is not None
        assert agent["name"] == "test-agent"

    def test_get_scoped_wrong_workspace(self):
        agent_id = self.registry.register("test-agent", "worker.processor", workspace_id="ws-1")
        agent = self.registry.get_scoped(agent_id, "ws-2")
        assert agent is None

    def test_list_with_workspace_filter(self):
        self.registry.register("agent-1", "worker.processor", workspace_id="ws-1")
        self.registry.register("agent-2", "worker.analyzer", workspace_id="ws-1")
        self.registry.register("agent-3", "monitor.watcher", workspace_id="ws-2")
        assert len(self.registry.list(workspace_id="ws-1")) == 2
        assert len(self.registry.list(workspace_id="ws-2")) == 1

    def test_count_by_workspace(self):
        self.registry.register("agent-1", "worker.processor", workspace_id="ws-1")
        self.registry.register("agent-2", "worker.analyzer", workspace_id="ws-2")
        assert self.registry.count(workspace_id="ws-1") == 1
        assert self.registry.count(workspace_id="ws-2") == 1
        assert self.registry.count() == 2

    def test_update_status_scoped_allowed(self):
        agent_id = self.registry.register("test-agent", "worker.processor", workspace_id="ws-1")
        assert self.registry.update_status_scoped(agent_id, AgentStatus.RUNNING, "ws-1")
        agent = self.registry.get(agent_id)
        assert agent["status"] == "running"

    def test_update_status_scoped_wrong_workspace(self):
        agent_id = self.registry.register("test-agent", "worker.processor", workspace_id="ws-1")
        assert not self.registry.update_status_scoped(agent_id, AgentStatus.RUNNING, "ws-2")

    def test_delete_scoped_allowed(self):
        agent_id = self.registry.register("test-agent", "worker.processor", workspace_id="ws-1")
        assert self.registry.delete_scoped(agent_id, "ws-1")
        assert self.registry.count() == 0

    def test_delete_scoped_wrong_workspace(self):
        agent_id = self.registry.register("test-agent", "worker.processor", workspace_id="ws-1")
        assert not self.registry.delete_scoped(agent_id, "ws-2")
        assert self.registry.count() == 1

    def test_cross_workspace_isolation(self):
        ws1_id = self.registry.register("agent", "worker.processor", workspace_id="ws-1")
        ws2_id = self.registry.register("agent", "worker.processor", workspace_id="ws-2")
        assert ws1_id != ws2_id
        assert len(self.registry.list(workspace_id="ws-1")) == 1
        assert len(self.registry.list(workspace_id="ws-2")) == 1
        assert len(self.registry.list(workspace_id="ws-3")) == 0


class TestAgentExecutorWorkspaceScope:
    def setup_method(self):
        self.executor = AgentExecutor()

    def test_executor_workspace_scoping(self):
        async def mock_handler(agent_id, task):
            return {"status": "success", "data": "processed"}

        async def run_test():
            return await self.executor.execute(
                agent_id="agent-1",
                task={"id": "task-1", "action": "run"},
                handler=mock_handler,
                workspace_id="ws-1"
            )

        exec_id = asyncio.run(run_test())
        assert exec_id is not None

        # Verify correct workspace access
        res = self.executor.get_result_scoped(exec_id, "ws-1")
        assert res is not None
        assert res["task_id"] == "task-1"

        # Verify cross-workspace blocking
        res_blocked = self.executor.get_result_scoped(exec_id, "ws-2")
        assert res_blocked is None

        # Verify listing results
        all_results = self.executor.list_results()
        assert len(all_results) == 1

        ws1_results = self.executor.list_results("ws-1")
        assert len(ws1_results) == 1

        ws2_results = self.executor.list_results("ws-2")
        assert len(ws2_results) == 0

