"""Unit tests for orphaned subprocess run timeout cancellation (bounty #2974)."""

import sys
import time
import pytest
from src.agent.runtime import AgentRuntime, RuntimeState


def test_subprocess_timeout_cancellation():
    runtime = AgentRuntime(default_timeout=1)

    # Command that sleeps for 5 seconds using python to ensure cross-platform compatibility
    command = [sys.executable, "-c", "import time; time.sleep(5)"]

    # Start the process with 1s timeout
    assert runtime.start(agent_id="agent-sleepy", command=command, timeout=1)
    assert runtime.is_running("agent-sleepy")
    assert runtime.get_state("agent-sleepy") == RuntimeState.RUNNING

    # Wait for the timeout to trigger and process to get cancelled
    time.sleep(1.8)

    # Verify process was cancelled and terminated
    assert not runtime.is_running("agent-sleepy")
    assert runtime.get_state("agent-sleepy") == RuntimeState.STOPPED


def test_subprocess_clean_stop_cancels_timer():
    runtime = AgentRuntime(default_timeout=5)

    command = [sys.executable, "-c", "import time; time.sleep(5)"]

    assert runtime.start(agent_id="agent-clean", command=command, timeout=5)
    assert runtime.is_running("agent-clean")

    # Stop cleanly
    assert runtime.stop("agent-clean")
    assert not runtime.is_running("agent-clean")
    assert runtime.get_state("agent-clean") == RuntimeState.STOPPED

    # Verify that timeout handle is popped and cleared
    assert "agent-clean" not in runtime._timeout_handles
