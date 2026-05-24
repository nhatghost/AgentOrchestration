import os
import tempfile
import pytest
from src.cli.main import cli


class TestCLICommands:
    def test_init_command_returns_success(self):
        code = cli(["init", "my_new_project"])
        assert code == 0

    def test_deploy_nonexistent_manifest_returns_failure(self):
        code = cli(["deploy", "nonexistent_manifest_file.yaml"])
        assert code == 1

    def test_deploy_existing_manifest_returns_success(self):
        with tempfile.NamedTemporaryFile(suffix=".yaml", delete=False) as f:
            f.write(b"manifest: {}")
            temp_path = f.name

        try:
            code = cli(["deploy", temp_path])
            assert code == 0
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_status_command_returns_success(self):
        code = cli(["status"])
        assert code == 0

    def test_logs_command_returns_success(self):
        code = cli(["logs", "agent_123"])
        assert code == 0

    def test_unknown_command_returns_failure(self):
        with pytest.raises(SystemExit):
            cli(["unknown_command"])
