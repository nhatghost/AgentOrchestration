"""Unit tests for per-endpoint rate limits (bounty #2915)."""

import time
import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient
from src.api.middleware import RateLimitMiddleware

app = FastAPI()
# Overall limit: 10 requests per 60 seconds
rate_limiter = RateLimitMiddleware(app, max_requests=10, window=60)
app.add_middleware(RateLimitMiddleware, max_requests=10, window=60)

# Configure custom limit on rate limiter
# Endpoint /api/v1/heavy is limited to 2 requests per 2 seconds
rate_limiter.endpoint_limiter.set_limit("/api/v1/heavy", max_requests=2, window=2.0)


@app.get("/api/v1/heavy")
def heavy_endpoint():
    return {"status": "ok"}


@app.get("/api/v1/normal")
def normal_endpoint():
    return {"status": "ok"}


def test_endpoint_rate_limiting():
    # Direct testing of EndpointRateLimiter
    from src.api.middleware import EndpointRateLimiter
    limiter = EndpointRateLimiter()
    limiter.set_limit("/api/v1/test", max_requests=2, window=1.0)

    # First two requests pass
    assert limiter.check("/api/v1/test", "client-a") is True
    assert limiter.check("/api/v1/test", "client-a") is True

    # Third request is blocked
    assert limiter.check("/api/v1/test", "client-a") is False

    # Different client is not blocked
    assert limiter.check("/api/v1/test", "client-b") is True

    # Wait for window to clear
    time.sleep(1.1)
    assert limiter.check("/api/v1/test", "client-a") is True


def test_api_middleware_rate_limiting():
    # Note: Starlette BaseHTTPMiddleware wraps the routing, we can test it directly
    from starlette.requests import Request
    from starlette.datastructures import Headers
    
    # Let's mock a simple call_next handler
    async def mock_call_next(request):
        from starlette.responses import Response
        return Response("OK")

    # Setup middleware directly
    middleware = RateLimitMiddleware(None, max_requests=5, window=10)
    middleware.endpoint_limiter.set_limit("/api/v1/heavy", max_requests=2, window=10.0)

    # Let's simulate starlette Request
    class MockConnection:
        def __init__(self):
            self.host = "127.0.0.1"
            self.port = 12345

    class MockRequest(Request):
        def __init__(self, path: str):
            scope = {
                "type": "http",
                "path": path,
                "headers": [],
                "client": ("127.0.0.1", 12345),
            }
            super().__init__(scope)

    # Request 1 & 2 pass
    import asyncio
    req1 = MockRequest("/api/v1/heavy")
    res1 = asyncio.run(middleware.dispatch(req1, mock_call_next))
    assert res1.status_code == 200

    req2 = MockRequest("/api/v1/heavy")
    res2 = asyncio.run(middleware.dispatch(req2, mock_call_next))
    assert res2.status_code == 200

    # Request 3 fails with 429
    req3 = MockRequest("/api/v1/heavy")
    res3 = asyncio.run(middleware.dispatch(req3, mock_call_next))
    assert res3.status_code == 429
    assert res3.headers.get("X-RateLimit-Endpoint") == "/api/v1/heavy"

    # Normal endpoint request passes
    req_norm = MockRequest("/api/v1/normal")
    res_norm = asyncio.run(middleware.dispatch(req_norm, mock_call_next))
    assert res_norm.status_code == 200
