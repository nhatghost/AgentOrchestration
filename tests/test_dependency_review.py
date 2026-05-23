"""Unit tests for dependency review security exception validator (bounty #2958)."""

import os
import tempfile
import pytest
import yaml
from scripts.dependency_review import load_exceptions, check_dependencies


def test_load_exceptions_valid():
    with tempfile.NamedTemporaryFile(suffix=".yml", mode="w", delete=False) as f:
        yaml.dump({
            "allowed_vulnerabilities": [
                {"package": "test-pkg", "cve": "CVE-1234", "reason": "test reasoning"}
            ]
        }, f)
        f_name = f.name

    try:
        data = load_exceptions(f_name)
        assert "allowed_vulnerabilities" in data
        assert data["allowed_vulnerabilities"][0]["package"] == "test-pkg"
    finally:
        os.unlink(f_name)


def test_load_exceptions_missing():
    # Loading non-existent file should return empty dict safely
    data = load_exceptions("nonexistent_exceptions_file.yml")
    assert data == {}


def test_check_dependencies_runs():
    with tempfile.NamedTemporaryFile(suffix=".yml", mode="w", delete=False) as f:
        yaml.dump({
            "allowed_vulnerabilities": [
                {"package": "test-pkg", "cve": "CVE-1234", "reason": "test reasoning"}
            ]
        }, f)
        f_name = f.name

    try:
        # Should run successfully and output configuration validation details
        assert check_dependencies("requirements.txt", f_name) is True
    finally:
        os.unlink(f_name)
