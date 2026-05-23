import pytest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError
from io import BytesIO

from src.webhook.shaping import SensitiveFieldFilter, EndpointValidator
from src.webhook.delivery import (
    WebhookDeliveryManager,
    DeliveryStatus,
    PayloadShape,
    DeliveryRecord,
)


class TestSensitiveFieldFilter:
    def setup_method(self):
        self.filter = SensitiveFieldFilter()

    def test_recursive_filtering_and_underscores(self):
        payload = {
            "id": "run-123",
            "name": "Production Agent",
            "_internal_run_id": "secret-run-id-999",
            "_retry_count": 3,
            "config": {
                "public_key": "abc",
                "secret_token": "token-123",
                "sandbox_limits": {"cpu_time": 60, "memory_mb": 512},
                "execution_context": "isolated",
            },
            "history": [
                {"event": "start", "_timestamp": 12345},
                {"event": "stop", "pod_name": "worker-pod-45"},
            ],
        }

        cleaned = self.filter.filter_payload(payload)

        # Ensure underscore fields are filtered
        assert "_internal_run_id" not in cleaned
        assert "_retry_count" not in cleaned
        assert "_timestamp" not in cleaned["history"][0]

        # Ensure sensitive list keys are filtered
        assert "secret_token" not in cleaned["config"]
        assert "sandbox_limits" not in cleaned["config"]
        assert "execution_context" not in cleaned["config"]
        assert "pod_name" not in cleaned["history"][1]

        # Ensure public safe fields remain intact
        assert cleaned["id"] == "run-123"
        assert cleaned["name"] == "Production Agent"
        assert cleaned["config"]["public_key"] == "abc"
        assert cleaned["history"][0]["event"] == "start"
        assert cleaned["history"][1]["event"] == "stop"


class TestEndpointValidator:
    def test_validate_safe_public_urls(self):
        assert EndpointValidator.validate_url("https://api.github.com/webhook")
        assert EndpointValidator.validate_url("http://example.com/callback")

    def test_block_invalid_protocols(self):
        assert not EndpointValidator.validate_url("ftp://example.com")
        assert not EndpointValidator.validate_url("file:///etc/passwd")
        assert not EndpointValidator.validate_url("gopher://example.com")

    def test_block_ssrf_and_private_ranges(self):
        # Localhost/Loopback
        assert not EndpointValidator.validate_url("http://localhost:8000")
        assert not EndpointValidator.validate_url("https://127.0.0.1/callback")
        # Private range A
        assert not EndpointValidator.validate_url("http://10.0.0.1/webhook")
        # Private range B
        assert not EndpointValidator.validate_url("https://172.16.5.4/event")
        # Private range C
        assert not EndpointValidator.validate_url("http://192.168.1.100/callback")
        # Link-local / Unspecified
        assert not EndpointValidator.validate_url("http://169.254.169.254/latest")
        assert not EndpointValidator.validate_url("http://0.0.0.0/alert")


class TestWebhookDeliveryManager:
    def setup_method(self):
        self.manager = WebhookDeliveryManager()

    @patch("src.webhook.delivery.urlopen")
    def test_valid_delivery_success(self, mock_urlopen):
        # Configure mock response
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        payload = {
            "id": "run-1",
            "type": "event.completed",
            "status": "success",
            "secret_key": "some-sensitive-stuff",
            "_internal_context": "internal",
        }

        record = self.manager.deliver(
            endpoint_id="end-1",
            workspace_id="ws-1",
            url="https://public-receiver.com/hook",
            payload=payload,
        )

        assert record.status == DeliveryStatus.SUCCESS
        assert record.attempts == 1
        assert record.error is None

        # Verify payload was cleaned before delivery
        assert "secret_key" not in record.payload
        assert "_internal_context" not in record.payload
        assert record.payload["id"] == "run-1"

    @patch("src.webhook.delivery.urlopen")
    def test_delivery_retry_behavior_on_failure(self, mock_urlopen):
        # Simulate HTTP errors for first 2 attempts, then success on 3rd
        mock_resp = MagicMock()
        mock_resp.status = 200

        mock_urlopen.side_effect = [
            HTTPError("url", 500, "Internal Error", {}, None),
            HTTPError("url", 502, "Bad Gateway", {}, None),
            MagicMock(status=200, __enter__=MagicMock(return_value=mock_resp)),
        ]

        record = self.manager.deliver(
            endpoint_id="end-2",
            workspace_id="ws-1",
            url="https://public-receiver.com/hook",
            payload={"event": "retry-test"},
            max_attempts=3,
        )

        assert record.status == DeliveryStatus.SUCCESS
        assert record.attempts == 3
        assert record.error is None

    @patch("src.webhook.delivery.urlopen")
    def test_rejected_delivery_on_410_gone(self, mock_urlopen):
        # Simulate 410 Gone response on first call
        mock_urlopen.side_effect = HTTPError("url", 410, "Gone", {}, None)

        record = self.manager.deliver(
            endpoint_id="end-3",
            workspace_id="ws-1",
            url="https://gone-receiver.com/hook",
            payload={"event": "cleanup"},
        )

        assert record.status == DeliveryStatus.REJECTED
        assert not self.manager.is_endpoint_enabled("end-3")

        # Future attempts to the same endpoint should be rejected instantly without network hits
        mock_urlopen.reset_mock()
        record_subsequent = self.manager.deliver(
            endpoint_id="end-3",
            workspace_id="ws-1",
            url="https://gone-receiver.com/hook",
            payload={"event": "subsequent"},
        )

        assert record_subsequent.status == DeliveryStatus.REJECTED
        assert record_subsequent.error == "Endpoint is disabled/rejected due to 410 Gone status."
        mock_urlopen.assert_not_called()

    @patch("src.webhook.delivery.urlopen")
    def test_idempotent_delivery_avoid_duplicate_calls(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        payload = {"event": "unique-event", "value": 42}

        # First delivery
        record1 = self.manager.deliver(
            endpoint_id="end-4",
            workspace_id="ws-2",
            url="https://public-receiver.com/hook",
            payload=payload,
        )
        assert record1.status == DeliveryStatus.SUCCESS
        assert mock_urlopen.call_count == 1

        # Second identical delivery
        record2 = self.manager.deliver(
            endpoint_id="end-4",
            workspace_id="ws-2",
            url="https://public-receiver.com/hook",
            payload=payload,
        )
        assert record2.status == DeliveryStatus.SUCCESS
        assert record2.id == record1.id  # Same record ID returned
        assert mock_urlopen.call_count == 1  # No duplicate request made

    @patch("src.webhook.delivery.urlopen")
    def test_workspace_isolation_policies(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        # Workspace 1 delivery
        self.manager.deliver(
            endpoint_id="end-5",
            workspace_id="workspace-alpha",
            url="https://receiver.com/ws1",
            payload={"event": "alpha"},
        )

        # Workspace 2 delivery
        self.manager.deliver(
            endpoint_id="end-6",
            workspace_id="workspace-beta",
            url="https://receiver.com/ws2",
            payload={"event": "beta"},
        )

        # Query and assert strict separation
        ws1_deliveries = self.manager.get_workspace_deliveries("workspace-alpha")
        ws2_deliveries = self.manager.get_workspace_deliveries("workspace-beta")

        assert len(ws1_deliveries) == 1
        assert ws1_deliveries[0].workspace_id == "workspace-alpha"
        assert ws1_deliveries[0].payload["event"] == "alpha"

        assert len(ws2_deliveries) == 1
        assert ws2_deliveries[0].workspace_id == "workspace-beta"
        assert ws2_deliveries[0].payload["event"] == "beta"

    @patch("src.webhook.delivery.urlopen")
    def test_payload_shaping_minimal(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        payload = {
            "id": "run-999",
            "type": "event.alert",
            "status": "active",
            "message": "Something happened!",
            "details": {"more": "data"},
        }

        record = self.manager.deliver(
            endpoint_id="end-7",
            workspace_id="ws-1",
            url="https://receiver.com/minimal",
            payload=payload,
            shape=PayloadShape.MINIMAL,
        )

        # In minimal shape, only id, type, and status must be kept
        assert record.payload == {
            "id": "run-999",
            "type": "event.alert",
            "status": "active",
        }
