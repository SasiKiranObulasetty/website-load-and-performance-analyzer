"""End-to-end API, persistence, SSRF guard, and report export tests."""

from __future__ import annotations

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient


def test_health_ui_demo_targets_and_presets(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ui = client.get("/")
    assert ui.status_code == 200
    assert "Website Load &amp; Performance Analyzer" in ui.text

    demo_fast = client.get("/demo-target?delay_ms=0")
    assert demo_fast.status_code == 200
    assert demo_fast.json()["ok"] is True

    demo_slow = client.get("/demo-slow?base_ms=1&spike_ms=5")
    assert demo_slow.status_code == 200
    assert demo_slow.json()["target"] == "demo-slow"

    presets = client.get("/api/presets")
    assert presets.status_code == 200
    assert len(presets.json()) >= 2


def test_benchmark_run_persistence_history_and_delete(client: TestClient) -> None:
    payload = {
        "name": "Local Fast Baseline",
        "target_url": "/demo-target?delay_ms=1",
        "method": "GET",
        "total_requests": 25,
        "concurrency": 5,
        "timeout_seconds": 5.0,
        "sla": {
            "max_p95_ms": 500.0,
            "max_error_rate_pct": 0.0,
            "min_rps": 5.0,
        },
    }

    res = client.post("/api/benchmarks/run", json=payload)
    assert res.status_code == 201
    created = res.json()
    run_id = created["id"]

    assert created["completed_requests"] == 25
    assert created["success_count"] == 25
    assert created["error_count"] == 0
    assert created["error_rate_pct"] == 0.0
    assert created["target_mode"] == "local_asgi"
    assert created["sla_passed"] is True
    assert created["status_distribution"] == {"200": 25}

    # Verify Run History list & single-run lookup
    history = client.get("/api/runs")
    assert history.status_code == 200
    assert any(item["id"] == run_id for item in history.json())

    detail = client.get(f"/api/runs/{run_id}")
    assert detail.status_code == 200
    assert detail.json()["name"] == "Local Fast Baseline"

    # Delete run and confirm 404 afterward
    deleted = client.delete(f"/api/runs/{run_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    assert client.delete(f"/api/runs/{run_id}").status_code == 404


def test_benchmark_demo_slow_triggers_sla_failure_on_tight_threshold(client: TestClient) -> None:
    payload = {
        "name": "Tight SLA Slow Endpoint",
        "target_url": "/demo-slow?base_ms=15&spike_ms=40",
        "method": "GET",
        "total_requests": 10,
        "concurrency": 5,
        "timeout_seconds": 5.0,
        "sla": {
            "max_p95_ms": 5.0,
            "max_error_rate_pct": 0.0,
            "min_rps": 10.0,
        },
    }
    res = client.post("/api/benchmarks/run", json=payload)
    assert res.status_code == 201
    data = res.json()
    assert data["p95_latency_ms"] > 5.0
    assert data["sla_passed"] is False


def test_report_exports_json_csv_markdown(client: TestClient) -> None:
    create_res = client.post(
        "/api/benchmarks/run",
        json={
            "name": "Export Verification Run",
            "target_url": "/demo-target?delay_ms=0",
            "method": "GET",
            "total_requests": 12,
            "concurrency": 4,
            "timeout_seconds": 5.0,
        },
    )
    assert create_res.status_code == 201
    run_id = create_res.json()["id"]

    # JSON export
    json_res = client.get(f"/api/runs/{run_id}/export?format=json")
    assert json_res.status_code == 200
    assert f"benchmark-run-{run_id}.json" in json_res.headers["content-disposition"]
    parsed_json = json.loads(json_res.text)
    assert parsed_json["id"] == run_id
    assert parsed_json["completed_requests"] == 12

    # CSV export
    csv_res = client.get(f"/api/runs/{run_id}/export?format=csv")
    assert csv_res.status_code == 200
    assert f"benchmark-run-{run_id}.csv" in csv_res.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(csv_res.text)))
    assert len(rows) == 1
    assert rows[0]["name"] == "Export Verification Run"
    assert rows[0]["completed_requests"] == "12"

    # Markdown export
    md_res = client.get(f"/api/runs/{run_id}/export?format=markdown")
    assert md_res.status_code == 200
    assert f"benchmark-run-{run_id}.md" in md_res.headers["content-disposition"]
    assert f"# Performance Benchmark Report — Run #{run_id}: Export Verification Run" in md_res.text
    assert "## Latency Percentiles (ms)" in md_res.text

    # Invalid format & missing run ID
    assert client.get(f"/api/runs/{run_id}/export?format=xml").status_code == 422
    assert client.get("/api/runs/999999/export?format=json").status_code == 404


def test_api_blocks_ssrf_and_enforces_validation_and_caps(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ssrf_loopback = client.post(
        "/api/benchmarks/run",
        json={
            "name": "SSRF Loopback Attempt",
            "target_url": "http://127.0.0.1:8000/demo-target",
            "total_requests": 5,
            "concurrency": 2,
        },
    )
    assert ssrf_loopback.status_code == 403

    ssrf_metadata = client.post(
        "/api/benchmarks/run",
        json={
            "name": "SSRF Metadata Attempt",
            "target_url": "http://169.254.169.254/latest/meta-data/",
            "total_requests": 5,
            "concurrency": 2,
        },
    )
    assert ssrf_metadata.status_code == 403

    recursive_path = client.post(
        "/api/benchmarks/run",
        json={
            "name": "Recursive Control Plane Attempt",
            "target_url": "/api/benchmarks/run",
            "total_requests": 5,
            "concurrency": 2,
        },
    )
    assert recursive_path.status_code == 403

    invalid_pydantic = client.post(
        "/api/benchmarks/run",
        json={
            "name": "Invalid Requests",
            "target_url": "/demo-target",
            "total_requests": 0,
            "concurrency": 2,
        },
    )
    assert invalid_pydantic.status_code == 422

    monkeypatch.setenv("MAX_REQUESTS_LIMIT", "10")
    cap_exceeded = client.post(
        "/api/benchmarks/run",
        json={
            "name": "Cap Exceeded",
            "target_url": "/demo-target",
            "total_requests": 15,
            "concurrency": 2,
        },
    )
    assert cap_exceeded.status_code == 400
