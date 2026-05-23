import sys
import pytest
from src.agent.runtime import AgentRuntime, RuntimeState


class TestAgentRuntimeTimeoutValidation:
    def test_invalid_negative_timeout_raises_value_error(self):
        runtime = AgentRuntime()
        agent_id = "agent-neg-timeout"

        # Even if agent is not running, negative timeout must fail immediately
        with pytest.raises(ValueError, match="timeout must be positive"):
            runtime.stop(agent_id, timeout=-5)

    def test_invalid_zero_timeout_raises_value_error(self):
        runtime = AgentRuntime()
        agent_id = "agent-zero-timeout"

        # Even if agent is not running, zero timeout must fail immediately
        with pytest.raises(ValueError, match="timeout must be positive"):
            runtime.stop(agent_id, timeout=0)

    def test_valid_timeout_with_nonexistent_agent(self):
        runtime = AgentRuntime()
        agent_id = "nonexistent-agent"

        # Valid positive timeout should not raise exception but return False
        assert not runtime.stop(agent_id, timeout=5)

    def test_valid_stop_flow(self):
        runtime = AgentRuntime()
        agent_id = "valid-stop-agent"
        # Run a process that sleeps so we can test stopping it
        command = [sys.executable, "-c", "import time; time.sleep(10)"]

        assert runtime.start(agent_id, command)
        assert runtime.is_running(agent_id)

        assert runtime.stop(agent_id, timeout=2)
        assert not runtime.is_running(agent_id)
        assert runtime.get_state(agent_id) in (RuntimeState.STOPPED, RuntimeState.CRASHED)
