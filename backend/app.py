"""FastAPI application entrypoint, routes, demo targets, and static UI mount."""

from __future__ import annotations

import asyncio
import json
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from backend.config import BASE_DIR, get_settings
from backend.db import get_db, init_db
from backend.models import BenchmarkRunResponse, LoadTestRequest
from backend.services.load_runner import run_load_test
from backend.services.report_exporter import (
    export_run_as_csv,
    export_run_as_json,
    export_run_as_markdown,
)
from backend.services.run_repository import (
    create_benchmark_run,
    delete_benchmark_run,
    get_benchmark_run,
    list_benchmark_runs,
)
from backend.services.url_guard import DisallowedTargetError, UrlValidationError

FRONTEND_DIR = BASE_DIR / "frontend"
PRESETS_PATH = BASE_DIR / "data" / "sla_presets.json"

_slow_request_counter = 0
_slow_counter_lock = asyncio.Lock()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize SQLite schema cleanly on application startup."""
    init_db()
    yield


app = FastAPI(
    title="Website Load & Performance Analyzer",
    version="1.0.0",
    description=(
        "Asynchronous concurrent HTTP/ASGI load benchmarking engine with "
        "percentile latency analytics, SLA verification, SQLite persistence, and multi-format report export."
    ),
    lifespan=lifespan,
)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_frontend() -> FileResponse:
    """Serve the interactive Web UI."""
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Frontend entrypoint not found.",
        )
    return FileResponse(index_path)


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Liveness/readiness endpoint."""
    return {
        "status": "ok",
        "service": "Website Load & Performance Analyzer",
    }


@app.api_route("/demo-target", methods=["GET", "POST", "HEAD"], tags=["demo-targets"])
async def demo_target(
    delay_ms: int = Query(default=4, ge=0, le=500),
    fail_rate: float = Query(default=0.0, ge=0.0, le=1.0),
) -> JSONResponse:
    """Safe built-in fast local target for load benchmarking and smoke tests."""
    if delay_ms > 0:
        await asyncio.sleep(delay_ms / 1000.0)

    if fail_rate > 0.0 and random.random() < fail_rate:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"ok": False, "target": "demo-target", "simulated_error": True},
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"ok": True, "target": "demo-target", "delay_ms": delay_ms},
    )


@app.api_route("/demo-slow", methods=["GET", "POST", "HEAD"], tags=["demo-targets"])
async def demo_slow(
    base_ms: int = Query(default=25, ge=0, le=500),
    spike_ms: int = Query(default=135, ge=0, le=1000),
) -> JSONResponse:
    """Safe built-in local target simulating realistic tail-latency spikes."""
    global _slow_request_counter
    async with _slow_counter_lock:
        _slow_request_counter += 1
        current = _slow_request_counter

    # Trigger deterministic tail spikes every 10th request plus light jitter.
    is_spike = current % 10 == 0
    jitter_ms = random.randint(0, 12)
    total_delay_ms = (spike_ms if is_spike else base_ms) + jitter_ms
    if total_delay_ms > 0:
        await asyncio.sleep(total_delay_ms / 1000.0)

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "ok": True,
            "target": "demo-slow",
            "tail_spike": is_spike,
            "simulated_delay_ms": total_delay_ms,
        },
    )


@app.get("/api/presets", tags=["benchmarks"])
async def get_presets() -> list[dict]:
    """Return preconfigured safe benchmark profiles for the UI."""
    if not PRESETS_PATH.exists():
        return []
    with PRESETS_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


@app.post(
    "/api/benchmarks/run",
    response_model=BenchmarkRunResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["benchmarks"],
)
async def execute_benchmark(
    payload: LoadTestRequest,
    db: Session = Depends(get_db),
) -> BenchmarkRunResponse:
    """Run an async concurrent load test, evaluate SLA, and persist results."""
    settings = get_settings()

    if payload.total_requests > settings.max_requests_limit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"total_requests exceeds server cap of {settings.max_requests_limit}.",
        )
    if payload.concurrency > settings.max_concurrency_limit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"concurrency exceeds server cap of {settings.max_concurrency_limit}.",
        )
    if payload.timeout_seconds > settings.max_timeout_seconds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"timeout_seconds exceeds server cap of {settings.max_timeout_seconds}s.",
        )

    try:
        execution = await run_load_test(
            payload,
            asgi_app=app,
            allow_private_targets=settings.allow_private_targets,
        )
    except DisallowedTargetError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except UrlValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return create_benchmark_run(db, request=payload, result=execution)


@app.get("/api/runs", response_model=list[BenchmarkRunResponse], tags=["runs"])
async def get_runs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[BenchmarkRunResponse]:
    """List persisted benchmark runs ordered newest-first."""
    return list_benchmark_runs(db, limit=limit, offset=offset)


@app.get("/api/runs/{run_id}", response_model=BenchmarkRunResponse, tags=["runs"])
async def get_run_detail(
    run_id: int,
    db: Session = Depends(get_db),
) -> BenchmarkRunResponse:
    """Retrieve a single benchmark run by ID."""
    run = get_benchmark_run(db, run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Benchmark run {run_id} not found.",
        )
    return run


@app.delete("/api/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["runs"])
async def remove_run(
    run_id: int,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a persisted benchmark run by ID."""
    deleted = delete_benchmark_run(db, run_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Benchmark run {run_id} not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/runs/{run_id}/export", tags=["runs"])
async def export_run_report(
    run_id: int,
    format: Literal["json", "csv", "markdown"] = Query(default="json"),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    """Export a persisted benchmark run as JSON, CSV, or Markdown."""
    run = get_benchmark_run(db, run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Benchmark run {run_id} not found.",
        )

    if format == "json":
        content = export_run_as_json(run)
        media_type = "application/json"
        ext = "json"
    elif format == "csv":
        content = export_run_as_csv(run)
        media_type = "text/csv; charset=utf-8"
        ext = "csv"
    else:
        content = export_run_as_markdown(run)
        media_type = "text/markdown; charset=utf-8"
        ext = "md"

    return PlainTextResponse(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="benchmark-run-{run_id}.{ext}"'
        },
    )
