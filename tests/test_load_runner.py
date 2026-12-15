"""Integration tests running real concurrent async load against a local FastAPI ASGI app."""

from __future__ import annotations

import asyncio

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend.models import LoadTestRequest, SlaConfig
from backend.services.load_runner import run_load_test


def test_real_concurrent_async_load_exact_count_and_concurrency() -> None:
    target_app = FastAPI()
    lock = asyncio.Lock()
    state = {"active": 0, "peak": 0, "total": 0}

    @target_app.get("/work")
    async def work() -> dict[str, int]:
        async with lock:
            state["active"] += 1
            state["total"] += 1
            if state["active"] > state["peak"]:
                state["peak"] = state["active"]
        await asyncio.sleep(0.02)
        async with lock:
            state["active"] -= 1
        return {"ok": 1}

    req = LoadTestRequest(
        name="ASGI Concurrency Verification",
        target_url="http://local-test.example.com/work",
        method="GET",
        total_requests=24,
        concurrency=6,
        timeout_seconds=5.0,
        sla=SlaConfig(max_p95_ms=500.0, max_error_rate_pct=0.0, min_rps=5.0),
    )

    result = asyncio.run(
        run_load_test(
            req,
            allow_private_targets=True,
            custom_transport=httpx.ASGITransport(app=target_app),
        )
    )

    assert state["total"] == 24
    assert state["peak"] > 1  # Confirms genuine concurrent async execution
    assert result.metrics.completed_requests == 24
    assert result.metrics.success_count == 24
    assert result.metrics.error_count == 0
    assert result.metrics.error_rate_pct == 0.0
    assert result.metrics.status_distribution == {"200": 24}
    assert result.metrics.min_latency_ms <= result.metrics.p50_latency_ms <= result.metrics.p95_latency_ms <= result.metrics.p99_latency_ms <= result.metrics.max_latency_ms
    assert result.metrics.sla_passed is True


def test_async_load_error_rate_and_header_body_forwarding() -> None:
    target_app = FastAPI()
    counter = {"n": 0}
    captured_headers: list[str | None] = []
    captured_bodies: list[str] = []

    @target_app.post("/submit")
    async def submit(request: Request) -> JSONResponse:
        counter["n"] += 1
        captured_headers.append(request.headers.get("x-perf-test"))
        captured_bodies.append((await request.body()).decode("utf-8"))
        # Every 4th request fails with HTTP 503 (5 errors out of 20 = 25%)
        if counter["n"] % 4 == 0:
            return JSONResponse(status_code=503, content={"err": "overload"})
        return JSONResponse(status_code=200, content={"ok": True})

    req = LoadTestRequest(
        name="Error Rate Verification",
        target_url="http://local-test.example.com/submit",
        method="POST",
        total_requests=20,
        concurrency=4,
        timeout_seconds=5.0,
        headers={"X-Perf-Test": "sdet-suite"},
        body='{"probe":true}',
        sla=SlaConfig(max_p95_ms=500.0, max_error_rate_pct=10.0, min_rps=1.0),
    )

    result = asyncio.run(
        run_load_test(
            req,
            allow_private_targets=True,
            custom_transport=httpx.ASGITransport(app=target_app),
        )
    )

    assert result.metrics.completed_requests == 20
    assert result.metrics.success_count == 15
    assert result.metrics.error_count == 5
    assert result.metrics.error_rate_pct == 25.0
    assert result.metrics.status_distribution == {"200": 15, "503": 5}
    assert result.metrics.sla_passed is False
    assert all(h == "sdet-suite" for h in captured_headers)
    assert all(b == '{"probe":true}' for b in captured_bodies)


def test_async_load_handles_request_timeouts_cleanly() -> None:
    target_app = FastAPI()

    @target_app.get("/hang")
    async def hang() -> dict[str, str]:
        await asyncio.sleep(0.25)
        return {"status": "late"}

    req = LoadTestRequest(
        name="Timeout Handling Test",
        target_url="http://local-test.example.com/hang",
        method="GET",
        total_requests=4,
        concurrency=2,
        timeout_seconds=0.08,
        sla=SlaConfig(max_p95_ms=500.0, max_error_rate_pct=0.0, min_rps=1.0),
    )

    result = asyncio.run(
        run_load_test(
            req,
            allow_private_targets=True,
            custom_transport=httpx.ASGITransport(app=target_app),
        )
    )

    assert result.metrics.completed_requests == 4
    assert result.metrics.error_count == 4
    assert result.metrics.error_rate_pct == 100.0
    assert result.metrics.status_distribution == {"NETWORK_ERROR": 4}
    assert result.metrics.sla_passed is False
    assert any("Timeout" in msg for msg in result.metrics.error_samples)
