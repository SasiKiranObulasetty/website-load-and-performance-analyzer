"""Asynchronous concurrent HTTP/ASGI load runner."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import httpx

from backend.models import LoadTestRequest
from backend.services.metrics import ComputedMetrics, RequestObservation, compute_benchmark_metrics
from backend.services.url_guard import ValidatedTarget, validate_target_url


@dataclass(frozen=True)
class LoadTestExecutionResult:
    """Complete execution output from the async load runner."""

    validated_target: ValidatedTarget
    metrics: ComputedMetrics


async def _execute_single_request(
    client: httpx.AsyncClient,
    request: LoadTestRequest,
    target_path_or_url: str,
) -> RequestObservation:
    """Send a single HTTP request and measure its latency and outcome."""
    started = time.perf_counter()
    try:
        response = await asyncio.wait_for(
            client.request(
                method=request.method,
                url=target_path_or_url,
                headers=request.headers or None,
                content=request.body.encode("utf-8") if request.body is not None else None,
            ),
            timeout=request.timeout_seconds,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        error_msg = (
            f"HTTP {response.status_code}"
            if response.status_code >= 400
            else None
        )
        return RequestObservation(
            latency_ms=elapsed_ms,
            status_code=response.status_code,
            error=error_msg,
        )
    except (httpx.TimeoutException, asyncio.TimeoutError):
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return RequestObservation(
            latency_ms=elapsed_ms,
            status_code=None,
            error=f"Timeout after {request.timeout_seconds}s",
        )
    except httpx.RequestError as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return RequestObservation(
            latency_ms=elapsed_ms,
            status_code=None,
            error=f"{type(exc).__name__}: {exc}",
        )


async def run_load_test(
    request: LoadTestRequest,
    *,
    asgi_app: Any | None = None,
    allow_private_targets: bool = False,
    custom_transport: httpx.AsyncBaseTransport | None = None,
) -> LoadTestExecutionResult:
    """Execute a bounded-concurrency asynchronous load test and compute metrics."""
    validated = validate_target_url(
        request.target_url,
        allow_private_targets=allow_private_targets,
    )

    client_kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(request.timeout_seconds),
        "follow_redirects": False,
        "limits": httpx.Limits(
            max_connections=max(request.concurrency, 10),
            max_keepalive_connections=max(request.concurrency, 10),
        ),
    }

    if custom_transport is not None:
        client_kwargs["transport"] = custom_transport
        if validated.mode == "local_asgi":
            client_kwargs["base_url"] = "http://local-asgi.test"
    elif validated.mode == "local_asgi":
        if asgi_app is None:
            raise ValueError("An ASGI app instance is required for local_asgi targets.")
        client_kwargs["transport"] = httpx.ASGITransport(app=asgi_app)
        client_kwargs["base_url"] = "http://local-asgi.test"

    worker_count = min(request.concurrency, request.total_requests)
    queue: asyncio.Queue[int] = asyncio.Queue()
    for idx in range(request.total_requests):
        queue.put_nowait(idx)

    observations: list[RequestObservation] = []
    observations_lock = asyncio.Lock()

    wall_started = time.perf_counter()
    async with httpx.AsyncClient(**client_kwargs) as client:

        async def worker() -> None:
            local_results: list[RequestObservation] = []
            while True:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                try:
                    obs = await _execute_single_request(
                        client,
                        request,
                        validated.normalized_url,
                    )
                    local_results.append(obs)
                finally:
                    queue.task_done()

            if local_results:
                async with observations_lock:
                    observations.extend(local_results)

        workers = [asyncio.create_task(worker()) for _ in range(worker_count)]
        await asyncio.gather(*workers)

    total_duration_ms = (time.perf_counter() - wall_started) * 1000.0
    metrics = compute_benchmark_metrics(
        observations,
        total_duration_ms=total_duration_ms,
        sla=request.sla,
    )
    return LoadTestExecutionResult(validated_target=validated, metrics=metrics)
