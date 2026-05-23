import sys
import time
import pytest
from src.agent.runtime import AgentRuntime, RuntimeState


class TestAgentRuntimeStateMapping:
    def test_zero_exit_mapped_to_stopped(self):
        runtime = AgentRuntime()
        agent_id = "agent-zero-exit"
        # Run a short-lived process that exits with code 0
        command = [sys.executable, "-c", "import sys; sys.exit(0)"]

        assert runtime.start(agent_id, command)
        assert runtime.is_running(agent_id)
        assert runtime.get_state(agent_id) == RuntimeState.RUNNING

        # Wait for the process to exit
        proc = runtime._processes[agent_id]
        proc.wait(timeout=5)

        # get_state should detect the zero exit code and map it to STOPPED
        state = runtime.get_state(agent_id)
        assert state == RuntimeState.STOPPED

    def test_nonzero_exit_mapped_to_crashed(self):
        runtime = AgentRuntime()
        agent_id = "agent-nonzero-exit"
        # Run a short-lived process that exits with code 1
        command = [sys.executable, "-c", "import sys; sys.exit(1)"]

        assert runtime.start(agent_id, command)
        assert runtime.is_running(agent_id)
        assert runtime.get_state(agent_id) == RuntimeState.RUNNING

        # Wait for the process to exit
        proc = runtime._processes[agent_id]
        proc.wait(timeout=5)

        # get_state should detect the non-zero exit code and map it to CRASHED
        state = runtime.get_state(agent_id)
        assert state == RuntimeState.CRASHED

    def test_manual_stop_preserves_stopped_state(self):
        runtime = AgentRuntime()
        agent_id = "agent-manual-stop"
        # Run a process that sleeps to allow manual stopping
        command = [sys.executable, "-c", "import time; time.sleep(10)"]

        assert runtime.start(agent_id, command)
        assert runtime.is_running(agent_id)
        assert runtime.get_state(agent_id) == RuntimeState.RUNNING

        # Trigger manual stop
        assert runtime.stop(agent_id)
        assert not runtime.is_running(agent_id)

        # State should be STOPPED
        assert runtime.get_state(agent_id) == RuntimeState.STOPPED
