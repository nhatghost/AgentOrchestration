"""Unit tests for RequestContextMiddleware and tenant isolation (bounty #3048)."""

import anyio
import pytest
from fastapi import FastAPI, Depends
from starlette.testclient import TestClient
from src.api.middleware import (
    RequestContextMiddleware,
    LoggingMiddleware,
    get_correlation_id,
    get_tenant_id,
    get_request_id,
)


def test_request_context_propagation():
    app = FastAPI()
    app.add_middleware(LoggingMiddleware)
    app.add_middleware(RequestContextMiddleware)

    @app.get("/api/test-context")
    def test_route():
        return {
            "correlation_id": get_correlation_id(),
            "tenant_id": get_tenant_id(),
            "request_id": get_request_id(),
        }

    client = TestClient(app)

    # 1. Custom headers
    headers = {
        "X-Correlation-ID": "custom-correlation-123",
        "X-Tenant-ID": "tenant-alpha",
    }
    response = client.get("/api/test-context", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["correlation_id"] == "custom-correlation-123"
    assert data["tenant_id"] == "tenant-alpha"
    assert data["request_id"] != ""

    # Response headers validation
    assert response.headers["X-Correlation-ID"] == "custom-correlation-123"
    assert response.headers["X-Tenant-ID"] == "tenant-alpha"
    assert response.headers["X-Request-ID"] == data["request_id"]

    # 2. Anonymous headers (Correlation generated automatically)
    response_anon = client.get("/api/test-context")
    assert response_anon.status_code == 200
    data_anon = response_anon.json()
    assert data_anon["correlation_id"] != ""
    assert data_anon["tenant_id"] == "anonymous"
    assert "X-Tenant-ID" not in response_anon.headers


def test_context_cleanup_on_error():
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)

    @app.get("/api/fail")
    def fail_route():
        raise ValueError("Trigger error")

    client = TestClient(app)
    response = client.get("/api/fail", headers={"X-Correlation-ID": "err-corr-id"})
    assert response.status_code == 500
    assert "Internal server error" in response.text
    assert response.headers["X-Correlation-ID"] == "err-corr-id"
    assert response.headers["X-Request-ID"] != ""

    # Verify context variables are reset to default
    assert get_correlation_id() == ""
    assert get_tenant_id() == ""
    assert get_request_id() == ""


@pytest.mark.anyio
async def test_tenant_isolation_concurrency():
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)

    @app.get("/api/isolated")
    async def isolated_route(sleep_time: float):
        tenant_before = get_tenant_id()
        # Simulated async IO boundary
        await anyio.sleep(sleep_time)
        tenant_after = get_tenant_id()
        # Ensure no cross-request pollution happened during sleep context switch
        return {"before": tenant_before, "after": tenant_after}

    from starlette.middleware import Middleware
    # Use standard httpx client in async context
    import httpx
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        async def run_request(tenant, delay):
            res = await ac.get(f"/api/isolated?sleep_time={delay}", headers={"X-Tenant-ID": tenant})
            assert res.status_code == 200
            data = res.json()
            assert data["before"] == tenant
            assert data["after"] == tenant

        # Run concurrent overlapping requests with different tenants
        async with anyio.create_task_group() as tg:
            tg.start_soon(run_request, "tenant-one", 0.1)
            tg.start_soon(run_request, "tenant-two", 0.05)
            tg.start_soon(run_request, "tenant-three", 0.02)
