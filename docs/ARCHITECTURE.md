# System Architecture — Website Load & Performance Analyzer

## Overview
The Website Load & Performance Analyzer is an asynchronous performance-benchmarking platform built with FastAPI, `asyncio`, `httpx`, and SQLite (via SQLAlchemy). It allows engineers to dispatch bounded-concurrency HTTP/ASGI load tests, evaluate latency percentiles (`min`, `avg`, `p50`, `p95`, `p99`, `max`), throughput (`RPS`), and error rates against SLA thresholds, persist benchmark history, and export reports in JSON, CSV, and Markdown.

## Request Lifecycle & Component Diagram

```mermaid
flowchart TD
    UI[Frontend Web UI /index.html] -->|POST /api/benchmarks/run| API[FastAPI Control Plane]
    API -->|Validate Payload| PYD[Pydantic LoadTestRequest]
    PYD -->|Validate Target| GUARD[url_guard.py SSRF & Path Guard]
    GUARD -->|Safe Local Path| ASGI[httpx.ASGITransport -> /demo-target, /demo-slow]
    GUARD -->|Public HTTP/HTTPS| HTTP[httpx.AsyncClient -> External Target]
    ASGI --> RUNNER[load_runner.py Async Worker Pool]
    HTTP --> RUNNER
    RUNNER -->|RequestObservation List| METRICS[metrics.py Percentiles & SLA Evaluator]
    METRICS -->|ComputedMetrics| REPO[run_repository.py SQLAlchemy ORM]
    REPO --> DB[(SQLite benchmarks.db)]
    API -->|GET /api/runs/{id}/export| EXP[report_exporter.py JSON / CSV / Markdown]
```

## Module Responsibilities

| Module | Responsibility |
| --- | --- |
| `backend/app.py` | FastAPI lifecycle (`lifespan`), REST API routes, `/health`, safe local targets (`/demo-target`, `/demo-slow`), static UI mount. |
| `backend/config.py` | Environment-driven runtime configuration (`DATABASE_URL`, request/concurrency/timeout caps, `ALLOW_PRIVATE_TARGETS`). |
| `backend/db.py` | Thread-safe SQLAlchemy engine/session factory binding and idempotent `init_db()` schema initialization. |
| `backend/models.py` | SQLAlchemy `BenchmarkRun` ORM table and Pydantic v2 validation/serialization schemas. |
| `backend/services/url_guard.py` | SSRF protection blocking private, loopback, link-local, metadata IPs, non-HTTP schemes, and recursive control-plane self-targets. |
| `backend/services/load_runner.py` | Bounded-concurrency `asyncio.Queue` worker pool using `httpx.AsyncClient` with `follow_redirects=False` and per-request timing (`time.perf_counter`). |
| `backend/services/metrics.py` | Linear-interpolated percentile calculator (`p50`, `p95`, `p99`), throughput (`RPS`), error rate, status distribution, and SLA threshold checks. |
| `backend/services/run_repository.py` | CRUD operations on `benchmark_runs` via SQLAlchemy ORM. |
| `backend/services/report_exporter.py` | Generates downloadable JSON, CSV, and Markdown benchmark reports. |

## Security & Safety Controls

1. **SSRF Protection (`url_guard.py`)**:
   - Allows `http://` and `https://` public targets only after hostname/IP and DNS resolution checks reject RFC 1918, loopback (`127.0.0.0/8`, `::1`), link-local/cloud metadata (`169.254.0.0/16`), multicast, and `.local`/`.internal` domains.
   - Disables HTTP redirect following (`follow_redirects=False`) during load runs so a public URL cannot redirect workers into internal addresses.
2. **Safe Built-in Local Targets**:
   - Only `/demo-target`, `/demo-slow`, and `/health` are accepted as relative local ASGI targets, preventing recursive self-targeting of `/api/benchmarks/run`.
3. **Bounded Resource Caps**:
   - Request count, concurrency, and timeout are bounded by both Pydantic field validators and server-side configuration caps.
