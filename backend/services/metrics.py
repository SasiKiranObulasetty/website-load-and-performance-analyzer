"""Performance metrics computation, percentile math, and SLA evaluation."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from backend.models import SlaCheckResult, SlaConfig


@dataclass(frozen=True)
class RequestObservation:
    """Outcome of a single HTTP/ASGI request executed by the load runner."""

    latency_ms: float
    status_code: int | None
    error: str | None = None

    @property
    def is_error(self) -> bool:
        """Return True if the request failed at transport level or returned HTTP >= 400."""
        if self.error is not None:
            return True
        if self.status_code is None:
            return True
        return self.status_code >= 400


@dataclass(frozen=True)
class ComputedMetrics:
    """Aggregated performance and SLA evaluation metrics."""

    completed_requests: int
    success_count: int
    error_count: int
    error_rate_pct: float
    total_duration_ms: float
    rps: float
    min_latency_ms: float
    avg_latency_ms: float
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    max_latency_ms: float
    status_distribution: dict[str, int]
    error_samples: list[str]
    sla_checks: list[SlaCheckResult]
    sla_passed: bool


def calculate_percentile(sorted_values: list[float], percentile: float) -> float:
    """Compute a linear-interpolated percentile (0 <= percentile <= 100) from sorted values.

    Uses the standard C=1 linear interpolation formula (matching NumPy/Excel PERCENTILE.INC):
        rank = (p / 100) * (n - 1)
    Returns 0.0 when `sorted_values` is empty.
    """
    if not sorted_values:
        return 0.0
    if not 0.0 <= percentile <= 100.0:
        raise ValueError(f"Percentile must be between 0 and 100, got {percentile}.")

    n = len(sorted_values)
    if n == 1:
        return float(sorted_values[0])

    rank = (percentile / 100.0) * (n - 1)
    lower_idx = math.floor(rank)
    upper_idx = math.ceil(rank)
    if lower_idx == upper_idx:
        return float(sorted_values[lower_idx])

    fraction = rank - lower_idx
    lower_val = sorted_values[lower_idx]
    upper_val = sorted_values[upper_idx]
    return float(lower_val + (upper_val - lower_val) * fraction)


def evaluate_sla(
    *,
    p95_latency_ms: float,
    error_rate_pct: float,
    rps: float,
    sla: SlaConfig,
) -> tuple[list[SlaCheckResult], bool]:
    """Evaluate benchmark metrics against configured SLA thresholds."""
    checks = [
        SlaCheckResult(
            metric="p95_latency_ms",
            threshold=f"<= {sla.max_p95_ms:.2f} ms",
            actual=f"{p95_latency_ms:.2f} ms",
            passed=p95_latency_ms <= sla.max_p95_ms,
        ),
        SlaCheckResult(
            metric="error_rate_pct",
            threshold=f"<= {sla.max_error_rate_pct:.2f}%",
            actual=f"{error_rate_pct:.2f}%",
            passed=error_rate_pct <= sla.max_error_rate_pct,
        ),
        SlaCheckResult(
            metric="rps",
            threshold=f">= {sla.min_rps:.2f} req/s",
            actual=f"{rps:.2f} req/s",
            passed=rps >= sla.min_rps,
        ),
    ]
    return checks, all(item.passed for item in checks)


def compute_benchmark_metrics(
    observations: list[RequestObservation],
    *,
    total_duration_ms: float,
    sla: SlaConfig,
) -> ComputedMetrics:
    """Aggregate raw request observations into latency percentiles, RPS, and SLA verdicts."""
    completed = len(observations)
    if completed == 0:
        checks, sla_passed = evaluate_sla(
            p95_latency_ms=0.0,
            error_rate_pct=0.0,
            rps=0.0,
            sla=sla,
        )
        return ComputedMetrics(
            completed_requests=0,
            success_count=0,
            error_count=0,
            error_rate_pct=0.0,
            total_duration_ms=round(max(total_duration_ms, 0.0), 3),
            rps=0.0,
            min_latency_ms=0.0,
            avg_latency_ms=0.0,
            p50_latency_ms=0.0,
            p95_latency_ms=0.0,
            p99_latency_ms=0.0,
            max_latency_ms=0.0,
            status_distribution={},
            error_samples=[],
            sla_checks=checks,
            sla_passed=sla_passed,
        )

    latencies = sorted(max(obs.latency_ms, 0.0) for obs in observations)
    error_count = sum(1 for obs in observations if obs.is_error)
    success_count = completed - error_count
    error_rate_pct = round((error_count / completed) * 100.0, 3)

    safe_duration_ms = max(total_duration_ms, 0.001)
    rps = round(completed / (safe_duration_ms / 1000.0), 3)

    status_counter: Counter[str] = Counter()
    error_samples: list[str] = []
    for obs in observations:
        key = str(obs.status_code) if obs.status_code is not None else "NETWORK_ERROR"
        status_counter[key] += 1
        if obs.error and len(error_samples) < 10 and obs.error not in error_samples:
            error_samples.append(obs.error)

    min_lat = round(latencies[0], 3)
    avg_lat = round(sum(latencies) / completed, 3)
    p50_lat = round(calculate_percentile(latencies, 50.0), 3)
    p95_lat = round(calculate_percentile(latencies, 95.0), 3)
    p99_lat = round(calculate_percentile(latencies, 99.0), 3)
    max_lat = round(latencies[-1], 3)

    checks, sla_passed = evaluate_sla(
        p95_latency_ms=p95_lat,
        error_rate_pct=error_rate_pct,
        rps=rps,
        sla=sla,
    )

    return ComputedMetrics(
        completed_requests=completed,
        success_count=success_count,
        error_count=error_count,
        error_rate_pct=error_rate_pct,
        total_duration_ms=round(safe_duration_ms, 3),
        rps=rps,
        min_latency_ms=min_lat,
        avg_latency_ms=avg_lat,
        p50_latency_ms=p50_lat,
        p95_latency_ms=p95_lat,
        p99_latency_ms=p99_lat,
        max_latency_ms=max_lat,
        status_distribution=dict(sorted(status_counter.items())),
        error_samples=error_samples,
        sla_checks=checks,
        sla_passed=sla_passed,
    )
