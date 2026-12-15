"""Unit tests for percentile math, metrics aggregation, and SLA evaluation."""

from __future__ import annotations

import pytest

from backend.models import SlaConfig
from backend.services.metrics import (
    RequestObservation,
    calculate_percentile,
    compute_benchmark_metrics,
    evaluate_sla,
)


def test_calculate_percentile_interpolation_and_edge_cases() -> None:
    assert calculate_percentile([], 95) == 0.0
    assert calculate_percentile([42.5], 99) == 42.5

    # [10, 20, 30, 40, 50]: p50 -> index 2 = 30.0; p95 -> rank 0.95*4 = 3.8 -> 40 + 0.8*10 = 48.0
    sample = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert calculate_percentile(sample, 0.0) == 10.0
    assert calculate_percentile(sample, 50.0) == 30.0
    assert calculate_percentile(sample, 95.0) == pytest.approx(48.0)
    assert calculate_percentile(sample, 99.0) == pytest.approx(49.6)
    assert calculate_percentile(sample, 100.0) == 50.0

    with pytest.raises(ValueError):
        calculate_percentile(sample, 101.0)


def test_compute_benchmark_metrics_mixed_outcomes() -> None:
    observations = [
        RequestObservation(latency_ms=10.0, status_code=200),
        RequestObservation(latency_ms=20.0, status_code=200),
        RequestObservation(latency_ms=30.0, status_code=201),
        RequestObservation(latency_ms=40.0, status_code=500, error="HTTP 500"),
        RequestObservation(latency_ms=100.0, status_code=None, error="Timeout after 0.1s"),
    ]
    sla = SlaConfig(max_p95_ms=80.0, max_error_rate_pct=10.0, min_rps=5.0)

    metrics = compute_benchmark_metrics(
        observations,
        total_duration_ms=500.0,
        sla=sla,
    )

    assert metrics.completed_requests == 5
    assert metrics.success_count == 3
    assert metrics.error_count == 2
    assert metrics.error_rate_pct == pytest.approx(40.0)
    assert metrics.rps == pytest.approx(10.0)
    assert metrics.min_latency_ms == pytest.approx(10.0)
    assert metrics.avg_latency_ms == pytest.approx(40.0)
    assert metrics.p50_latency_ms == pytest.approx(30.0)
    assert metrics.p95_latency_ms == pytest.approx(88.0)
    assert metrics.max_latency_ms == pytest.approx(100.0)
    assert metrics.status_distribution == {"200": 2, "201": 1, "500": 1, "NETWORK_ERROR": 1}
    assert metrics.sla_passed is False
    assert len(metrics.error_samples) == 2


def test_compute_benchmark_metrics_empty_observations() -> None:
    metrics = compute_benchmark_metrics(
        [],
        total_duration_ms=0.0,
        sla=SlaConfig(max_p95_ms=100.0, max_error_rate_pct=1.0, min_rps=0.0),
    )
    assert metrics.completed_requests == 0
    assert metrics.rps == 0.0
    assert metrics.p95_latency_ms == 0.0
    assert metrics.sla_passed is True


def test_evaluate_sla_pass_and_fail_thresholds() -> None:
    sla = SlaConfig(max_p95_ms=200.0, max_error_rate_pct=2.0, min_rps=50.0)

    checks_pass, passed = evaluate_sla(
        p95_latency_ms=120.0,
        error_rate_pct=1.0,
        rps=75.0,
        sla=sla,
    )
    assert passed is True
    assert all(c.passed for c in checks_pass)

    checks_fail, failed = evaluate_sla(
        p95_latency_ms=250.0,
        error_rate_pct=3.5,
        rps=30.0,
        sla=sla,
    )
    assert failed is False
    assert [c.passed for c in checks_fail] == [False, False, False]
