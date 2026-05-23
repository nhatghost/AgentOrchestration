import json
import time
import uuid
from enum import Enum
from typing import Any, Dict, List, Optional
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from .shaping import SensitiveFieldFilter, EndpointValidator


class DeliveryStatus(Enum):
    SUCCESS = "success"
    FAILED = "failed"
    PENDING = "pending"
    REJECTED = "rejected"  # E.g., when receiving a 410 Gone


class PayloadShape(Enum):
    DEFAULT = "default"
    MINIMAL = "minimal"
    FULL = "full"


class DeliveryRecord:
    def __init__(
        self,
        endpoint_id: str,
        workspace_id: str,
        url: str,
        payload: Dict[str, Any],
        status: DeliveryStatus = DeliveryStatus.PENDING,
        id: str = None,
        attempts: int = 0,
        error: Optional[str] = None,
        created_at: float = None,
    ):
        self.id = id or str(uuid.uuid4())
        self.endpoint_id = endpoint_id
        self.workspace_id = workspace_id
        self.url = url
        self.payload = payload
        self.status = status
        self.attempts = attempts
        self.error = error
        self.created_at = created_at or time.monotonic()


class WebhookDeliveryManager:
    def __init__(self, filter_instance: SensitiveFieldFilter = None):
        self.filter = filter_instance or SensitiveFieldFilter()
        self._deliveries: Dict[str, DeliveryRecord] = {}
        # Tracks active/disabled state for endpoint IDs: {endpoint_id: is_active}
        self._endpoints_state: Dict[str, bool] = {}
        # Map payloads to delivery record IDs for idempotency check: {idempotency_key: delivery_id}
        self._idempotency_index: Dict[str, str] = {}

    def _generate_idempotency_key(self, endpoint_id: str, payload: Dict[str, Any]) -> str:
        """Create a stable hash key from the endpoint ID and payload for idempotency checking."""
        serialized = json.dumps(payload, sort_keys=True)
        return f"{endpoint_id}:{serialized}"

    def check_idempotent(self, endpoint_id: str, payload: Dict[str, Any]) -> bool:
        """Check if this specific endpoint-payload combo has already been successfully processed."""
        key = self._generate_idempotency_key(endpoint_id, payload)
        if key in self._idempotency_index:
            delivery_id = self._idempotency_index[key]
            record = self._deliveries.get(delivery_id)
            if record and record.status == DeliveryStatus.SUCCESS:
                return True
        return False

    def get_delivery(self, delivery_id: str) -> Optional[DeliveryRecord]:
        return self._deliveries.get(delivery_id)

    def get_workspace_deliveries(self, workspace_id: str) -> List[DeliveryRecord]:
        """Workspace Isolation: Only return delivery records belonging to the requested workspace."""
        return [rec for rec in self._deliveries.values() if rec.workspace_id == workspace_id]

    def is_endpoint_enabled(self, endpoint_id: str) -> bool:
        return self._endpoints_state.get(endpoint_id, True)

    def disable_endpoint(self, endpoint_id: str) -> None:
        self._endpoints_state[endpoint_id] = False

    def deliver(
        self,
        endpoint_id: str,
        workspace_id: str,
        url: str,
        payload: Dict[str, Any],
        shape: PayloadShape = PayloadShape.DEFAULT,
        max_attempts: int = 3,
        timeout: float = 2.0,
    ) -> DeliveryRecord:
        """Deliver a shaped webhook payload to the destination URL, enforcing security and policies."""
        # 1. Enforce endpoint state check
        if not self.is_endpoint_enabled(endpoint_id):
            record = DeliveryRecord(
                endpoint_id=endpoint_id,
                workspace_id=workspace_id,
                url=url,
                payload=payload,
                status=DeliveryStatus.REJECTED,
                error="Endpoint is disabled/rejected due to 410 Gone status.",
            )
            self._deliveries[record.id] = record
            return record

        # 2. SSRF / Valid URL validation
        if not EndpointValidator.validate_url(url):
            record = DeliveryRecord(
                endpoint_id=endpoint_id,
                workspace_id=workspace_id,
                url=url,
                payload=payload,
                status=DeliveryStatus.FAILED,
                error="Invalid URL or blocked internal SSRF address pattern.",
            )
            self._deliveries[record.id] = record
            return record

        # 3. Shape and sanitize payload to prevent internal run metadata leaks
        cleaned_payload = self.filter.filter_payload(payload)

        # Apply shaping rules based on shape selection
        if shape == PayloadShape.MINIMAL:
            # Strip everything except id, type, and status
            cleaned_payload = {
                k: v for k, v in cleaned_payload.items()
                if k in {"id", "type", "status", "event"}
            }

        # 4. Check idempotency
        key = self._generate_idempotency_key(endpoint_id, cleaned_payload)
        if key in self._idempotency_index:
            existing_id = self._idempotency_index[key]
            existing_record = self._deliveries.get(existing_id)
            if existing_record and existing_record.status == DeliveryStatus.SUCCESS:
                # Return already completed record to achieve strict idempotency
                return existing_record

        # Create new delivery record
        record = DeliveryRecord(
            endpoint_id=endpoint_id,
            workspace_id=workspace_id,
            url=url,
            payload=cleaned_payload,
            status=DeliveryStatus.PENDING,
        )
        self._deliveries[record.id] = record

        # 5. Dispatch and retry mechanism
        for attempt in range(1, max_attempts + 1):
            record.attempts = attempt
            req = Request(
                url,
                data=json.dumps(cleaned_payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-Workspace-ID": workspace_id,
                    "User-Agent": "AgentOrchestration-Webhook-Dispatcher/2.0",
                },
                method="POST",
            )
            try:
                with urlopen(req, timeout=timeout) as resp:
                    resp_code = resp.status
                    if 200 <= resp_code < 300:
                        record.status = DeliveryStatus.SUCCESS
                        record.error = None
                        # Save in idempotency map
                        self._idempotency_index[key] = record.id
                        break
            except HTTPError as e:
                record.error = f"HTTP Error {e.code}: {e.reason}"
                # Handle 410 Gone: permanent endpoint rejection
                if e.code == 410:
                    record.status = DeliveryStatus.REJECTED
                    self.disable_endpoint(endpoint_id)
                    break
                record.status = DeliveryStatus.FAILED
            except (URLError, Exception) as e:
                record.error = str(e)
                record.status = DeliveryStatus.FAILED

            # Quick backoff if there are more attempts
            if attempt < max_attempts and record.status == DeliveryStatus.FAILED:
                time.sleep(0.01)

        return record
