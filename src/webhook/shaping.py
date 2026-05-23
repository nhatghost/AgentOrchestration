import re
from typing import Any, Dict, List, Union, Set

class SensitiveFieldFilter:
    def __init__(self, custom_sensitive_keys: Union[List[str], Set[str]] = None):
        self.sensitive_keys = set()
        if custom_sensitive_keys:
            self.sensitive_keys.update(custom_sensitive_keys)

    def _is_sensitive(self, key: str) -> bool:
        k_lower = key.lower()
        if "public" in k_lower:
            return False

        sensitive_patterns = {
            "secret", "token", "password", "key", "credential", "auth",
            "internal_run_id", "execution_context", "sandbox_limits", "pod_name",
            "internal_api_key"
        }
        for pattern in sensitive_patterns:
            if pattern in k_lower:
                return True

        for custom in self.sensitive_keys:
            if custom.lower() in k_lower:
                return True

        return False

    def filter_payload(self, payload: Any) -> Any:
        """Recursively filter sensitive fields from any dict or list payload."""
        if isinstance(payload, dict):
            cleaned = {}
            for k, v in payload.items():
                # Skip any field starting with underscores (internal run metadata)
                if k.startswith("_"):
                    continue
                # Skip sensitive keys matching security patterns
                if self._is_sensitive(k):
                    continue
                # Recurse
                cleaned[k] = self.filter_payload(v)
            return cleaned
        elif isinstance(payload, list):
            return [self.filter_payload(item) for item in payload]
        return payload



class PayloadShapingMiddleware:
    def __init__(self, filter_instance: SensitiveFieldFilter = None):
        self.filter = filter_instance or SensitiveFieldFilter()

    async def shape_response(self, response_data: Dict[str, Any]) -> Dict[str, Any]:
        """Shape response payload before dispatching public events."""
        return self.filter.filter_payload(response_data)


class EndpointValidator:
    @staticmethod
    def validate_url(url: str) -> bool:
        """Validate destination URL to prevent SSRF and invalid addresses."""
        if not url or not isinstance(url, str):
            return False
        # Block internal addresses like localhost, loopback, private ranges
        url_lower = url.lower()
        if not (url_lower.startswith("http://") or url_lower.startswith("https://")):
            return False
        # SSRF checks
        invalid_patterns = [
            r"localhost",
            r"127\.\d+\.\d+\.\d+",
            r"10\.\d+\.\d+\.\d+",
            r"192\.168\.\d+\.\d+",
            r"172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+",
            r"0\.0\.0\.0",
            r"169\.254\.\d+\.\d+",
        ]
        for pattern in invalid_patterns:
            if re.search(pattern, url_lower):
                return False
        return True
