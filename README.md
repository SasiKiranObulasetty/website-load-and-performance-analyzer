# Website Load & Performance Analyzer

An asynchronous HTTP/ASGI load benchmarking, tail-latency analysis, and SLA verification platform built with **FastAPI**, **`asyncio`**, **`httpx`**, and **SQLite** (SQLAlchemy ORM).

---

## Overview & Problem

Developers frequently deploy APIs and web endpoints without measuring how they behave under concurrent load—relying on single-request smoke checks that hide throughput limits (**RPS**), tail latency spikes (**p95 / p99**), timeout behavior, and partial error rates.

**Website Load & Performance Analyzer** provides a self-contained performance engineering workbench that dispatches bounded-concurrency asynchronous traffic, evaluates responses against explicit Service Level Agreement (SLA) thresholds, persists benchmark history in SQLite, and exports reproducible reports in **JSON**, **CSV**, and **Markdown**.

---

## Motivation & Objectives

- **Quantify Tail Latency & Throughput:** Compute `min`, `avg`, `p50`, `p95`, `p99`, and `max` latency alongside wall-clock requests per second (`RPS`) and HTTP status code distributions.
- **Automate SLA Gates:** Fail or pass benchmark runs deterministically against configurable thresholds (`max_p95_ms`, `max_error_rate_pct`, `min_rps`).
- **Benchmark Safely Locally & Externally:** Include safe in-process ASGI demo targets (`/demo-target`, `/demo-slow`) while enforcing strict SSRF and host-validation controls on external URLs.
- **Persist & Export Evidence:** Store every benchmark run in SQLite and export audit-ready JSON, CSV, or Markdown reports.

---

## Key Features

- **Async Concurrent Load Engine (`backend/services/load_runner.py`):** Bounded `asyncio.Queue` worker pool driving `httpx.AsyncClient` with `asyncio.wait_for` per-request timeout enforcement, custom HTTP methods (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD`, `OPTIONS`), headers, and payloads.
- **Percentile & SLA Analytics (`backend/services/metrics.py`):** Linear-interpolated latency percentiles (`p50`, `p95`, `p99`), error-rate tracking (HTTP `>= 400` and transport/timeout failures), status distribution counters, and itemized SLA assertions.
- **SSRF & Self-Target Guard (`backend/services/url_guard.py`):** Blocks private/loopback/link-local/cloud-metadata IPs, `.local`/`.internal` hostnames, non-HTTP schemes, embedded URL credentials, DNS rebinding to private ranges, and recursive targeting of control-plane routes (`/api/...`), while disabling HTTP auto-redirects (`follow_redirects=False`).
- **Safe Built-in Local Targets (`backend/app.py`):**
  - `/demo-target`: Fast local ASGI endpoint supporting optional `delay_ms` and `fail_rate` query parameters for baseline and error-budget testing.
  - `/demo-slow`: Local ASGI endpoint with periodic tail-latency spikes to demonstrate `p95` / `p99` divergence.
- **Interactive Web Dashboard (`frontend/`):** Load Test Configurator with one-click presets, KPI cards, latency percentile bar chart, SLA checklist, status code pills, SQLite Run History table, and JSON/CSV/Markdown export + Markdown preview modal.

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| **API & Control Plane** | FastAPI, Pydantic v2, Uvicorn |
| **Async Load Engine** | Python `asyncio`, `httpx.AsyncClient`, `httpx.ASGITransport` |
| **Persistence** | SQLite + SQLAlchemy 2.x ORM |
| **Frontend UI** | Vanilla HTML5, CSS3, ES6+ JavaScript (no external CDN dependencies) |
| **Testing** | `pytest`, FastAPI `TestClient` |

---

## Architecture

```mermaid
flowchart TD
    UI[Frontend Web UI /] -->|POST /api/benchmarks/run| API[FastAPI Control Plane]
    API -->|Validate Payload| PYD[Pydantic LoadTestRequest]
    PYD -->|Validate Target| GUARD[SSRF & Host Validation Guard]
    GUARD -->|Safe Local Path| ASGI[httpx.ASGITransport -> /demo-target & /demo-slow]
    GUARD -->|Allowed Public URL| HTTP[httpx.AsyncClient -> External Target]
    ASGI --> RUNNER[Async Worker Pool]
    HTTP --> RUNNER
    RUNNER -->|Observations| METRICS[Percentile & SLA Engine]
    METRICS -->|Computed Metrics| REPO[SQLAlchemy Run Repository]
    REPO --> DB[(SQLite benchmarks.db)]
    API -->|GET /api/runs/id/export| EXP[JSON / CSV / Markdown Exporter]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for module responsibilities and security design details.

---

## Directory Structure

```text
Website_Load_and_Performance_Analyzer/
├── backend/
│   ├── __init__.py
│   ├── app.py                     # FastAPI app, lifespan, API routes, /demo-target, /demo-slow
│   ├── config.py                  # Environment-driven configuration
│   ├── db.py                      # SQLAlchemy engine, sessions, idempotent init_db()
│   ├── models.py                  # ORM BenchmarkRun model + Pydantic schemas
│   └── services/
│       ├── __init__.py
│       ├── load_runner.py         # Async concurrent load engine
│       ├── metrics.py             # Percentiles, RPS, error rate, SLA checks
│       ├── report_exporter.py     # JSON, CSV, and Markdown report generators
│       ├── run_repository.py      # SQLite CRUD persistence layer
│       └── url_guard.py           # SSRF & host validation guard
├── data/
│   └── sla_presets.json           # Built-in safe benchmark SLA profiles
├── deploy/
│   ├── .env.example               # Sample environment configuration
│   ├── Dockerfile                 # Container image definition
│   ├── docker-compose.yml         # Local container orchestration
│   └── render.yaml                # Render deployment blueprint
├── docs/
│   └── ARCHITECTURE.md            # System architecture & security notes
├── frontend/
│   ├── index.html                 # Dashboard markup
│   ├── styles.css                 # Responsive telemetry UI styles
│   └── app.js                     # API client, charts, history, and export handlers
├── tests/
│   ├── conftest.py                # Isolated temporary SQLite DB fixture
│   ├── test_api_and_exports.py    # FastAPI endpoints, SSRF HTTP 403, exports
│   ├── test_load_runner.py        # Concurrent async ASGI load, error rate, timeout tests
│   ├── test_metrics.py            # Percentile math & SLA evaluation unit tests
│   └── test_url_guard.py          # SSRF & URL validation guard unit tests
├── .gitignore
├── README.md
└── requirements.txt
```

---

## Prerequisites & Setup

- **Python 3.11+** (tested on Python 3.14.0)
- `pip` / virtual environment

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

---

## Environment Variables

Configure via environment variables or `deploy/.env.example`:

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `Website Load & Performance Analyzer` | Application display name |
| `DATABASE_URL` | `sqlite:///./data/benchmarks.db` | SQLAlchemy database connection URI |
| `MAX_REQUESTS_LIMIT` | `5000` | Server-side upper bound on `total_requests` per run |
| `MAX_CONCURRENCY_LIMIT` | `200` | Server-side upper bound on `concurrency` |
| `MAX_TIMEOUT_SECONDS` | `30.0` | Server-side upper bound on per-request timeout |
| `ALLOW_PRIVATE_TARGETS` | `false` | Set `true` only in controlled private test networks to bypass private-IP SSRF blocking |

---

## Verified Run & Test Commands

### Run the Application

```bash
uvicorn backend.app:app --host 0.0.0.0 --port 8000 --reload
```

Open `http://localhost:8000/` in a browser for the interactive Web UI, or `http://localhost:8000/docs` for Swagger/OpenAPI documentation.

### Run the Test Suite

Verified test run from the project root:

```bash
python -m pytest tests -v
```

Observed result after the final edit:

- **`30 passed, 0 failed`** (`30 passed, 1 warning in 3.22s`) covering percentile interpolation, SLA evaluation, SSRF/host validation, real concurrent async ASGI load execution, error-rate calculation, timeout handling, SQLite persistence, and JSON/CSV/Markdown report exports.

---

## Deployment

Container and PaaS manifests are provided in `deploy/`:

- `deploy/Dockerfile`: Python 3.12-slim container running `uvicorn backend.app:app`.
- `deploy/docker-compose.yml`: Maps port `8000` with a persistent `/app/data` volume for SQLite.
- `deploy/render.yaml`: Render web service specification with `/health` check.

> **Note:** `deploy/Dockerfile` and `deploy/docker-compose.yml` are ready for container environments; Docker daemon is not installed on the local Windows build host, so a container build was not executed locally.

---

## Limitations

- Single-node async worker pool (`asyncio` + `httpx`) is intended for developer benchmarking, smoke load verification, and CI SLA gates rather than multi-node distributed traffic generation (tens of thousands of RPS).
- SQLite is suited for single-instance persistence; high-concurrency multi-instance deployments should point `DATABASE_URL` to a client-server database such as PostgreSQL.
- No user authentication or multi-tenant RBAC is included in this standalone workbench.
