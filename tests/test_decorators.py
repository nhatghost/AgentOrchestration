import pytest
from src.sdk.decorators import task, agent, on_event


class TestSDKDecorators:
    def test_task_decorator_metadata(self):
        @task(name="custom_task", retries=3, timeout=60)
        async def my_task():
            pass

        # Verify that the returned wrapper itself has the metadata
        assert hasattr(my_task, "__task_config__")
        assert my_task.__task_config__["name"] == "custom_task"
        assert my_task.__task_config__["retries"] == 3
        assert my_task.__task_config__["timeout"] == 60

    def test_task_decorator_default_name(self):
        @task()
        async def another_task():
            pass

        assert hasattr(another_task, "__task_config__")
        assert another_task.__task_config__["name"] == "another_task"

    def test_agent_decorator_metadata(self):
        @agent(name="my_agent", version="2.0.0", description="Super agent")
        class MyAgent:
            pass

        assert hasattr(MyAgent, "__agent_config__")
        assert MyAgent.__agent_config__["name"] == "my_agent"
        assert MyAgent.__agent_config__["version"] == "2.0.0"
        assert MyAgent.__agent_config__["description"] == "Super agent"

    def test_on_event_decorator_metadata(self):
        @on_event(event_type="user.created")
        async def handle_user_created():
            pass

        assert hasattr(handle_user_created, "__event_handler__")
        assert handle_user_created.__event_handler__ == "user.created"
