"""Unit tests for TraceAggregator and trace memory limit enforcement (bounty #3043)."""

import pytest
from src.common.trace import TraceAggregator, TraceEntry, TraceMemoryLimitError
from src.agent.runtime import AgentRuntime


def test_trace_entry_size_estimation():
    entry = TraceEntry("t-123", "a-456", "step_run", {"info": "detailed description of execution step"})
    size = entry.size_bytes()
    # Ensure minimum base size is accounted for
    assert size > 100
    assert entry.to_dict()["trace_id"] == "t-123"


def test_trace_aggregator_memory_limit():
    # Set ultra-low memory limit of 200 bytes to easily trigger limit enforcement
    aggregator = TraceAggregator(memory_limit_bytes=200)

    # First entry should succeed
    assert aggregator.record("t1", "a1", "event1", {"data": "short"}) is True
    assert aggregator.entry_count == 1
    assert aggregator.rejected_count == 0

    # Second large entry should exceed 200 bytes limit and get rejected
    payload = {"large_field": "x" * 150}
    assert aggregator.record("t2", "a2", "event2", payload) is False
    assert aggregator.entry_count == 1
    assert aggregator.rejected_count == 1


def test_trace_aggregator_flush():
    aggregator = TraceAggregator(memory_limit_bytes=5000)
    aggregator.record("t1", "a1", "event1", {"x": "y"})
    aggregator.record("t2", "a2", "event2", {"x": "z"})

    assert aggregator.entry_count == 2
    assert aggregator.current_size_bytes > 0

    flushed = aggregator.flush()
    assert len(flushed) == 2
    assert flushed[0]["trace_id"] == "t1"
    assert flushed[1]["trace_id"] == "t2"

    # Aggregator should be empty after flush
    assert aggregator.entry_count == 0
    assert aggregator.current_size_bytes == 0


def test_agent_runtime_trace_integration():
    runtime = AgentRuntime(trace_limit_bytes=1000)
    assert runtime.trace_aggregator.memory_limit_bytes == 1000
    assert runtime.trace_aggregator.record("tr-99", "ag-01", "init") is True
