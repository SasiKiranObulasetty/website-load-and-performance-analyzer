"""Database repository for persisting and querying benchmark runs."""

from __future__ import annotations

import json

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.models import BenchmarkRun, BenchmarkRunResponse, LoadTestRequest
from backend.services.load_runner import LoadTestExecutionResult


def create_benchmark_run(
    db: Session,
    *,
    request: LoadTestRequest,
    result: LoadTestExecutionResult,
) -> BenchmarkRunResponse:
    """Persist a completed benchmark execution to SQLite and return the API DTO."""
    m = result.metrics
    row = BenchmarkRun(
        name=request.name,
        target_url=result.validated_target.normalized_url,
        target_mode=result.validated_target.mode,
        method=request.method,
        total_requests=request.total_requests,
        concurrency=request.concurrency,
        timeout_seconds=request.timeout_seconds,
        completed_requests=m.completed_requests,
        success_count=m.success_count,
        error_count=m.error_count,
        error_rate_pct=m.error_rate_pct,
        total_duration_ms=m.total_duration_ms,
        rps=m.rps,
        min_latency_ms=m.min_latency_ms,
        avg_latency_ms=m.avg_latency_ms,
        p50_latency_ms=m.p50_latency_ms,
        p95_latency_ms=m.p95_latency_ms,
        p99_latency_ms=m.p99_latency_ms,
        max_latency_ms=m.max_latency_ms,
        status_distribution_json=json.dumps(m.status_distribution, sort_keys=True),
        error_samples_json=json.dumps(m.error_samples),
        sla_config_json=json.dumps(request.sla.model_dump()),
        sla_details_json=json.dumps([c.model_dump() for c in m.sla_checks]),
        sla_passed=m.sla_passed,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return BenchmarkRunResponse.from_orm_run(row)


def list_benchmark_runs(db: Session, *, limit: int = 50, offset: int = 0) -> list[BenchmarkRunResponse]:
    """Return persisted benchmark runs ordered newest-first."""
    stmt = (
        select(BenchmarkRun)
        .order_by(desc(BenchmarkRun.id))
        .limit(limit)
        .offset(offset)
    )
    rows = db.execute(stmt).scalars().all()
    return [BenchmarkRunResponse.from_orm_run(row) for row in rows]


def get_benchmark_run(db: Session, run_id: int) -> BenchmarkRunResponse | None:
    """Fetch a single benchmark run by primary key."""
    row = db.get(BenchmarkRun, run_id)
    if row is None:
        return None
    return BenchmarkRunResponse.from_orm_run(row)


def delete_benchmark_run(db: Session, run_id: int) -> bool:
    """Delete a benchmark run by primary key; return True if deleted."""
    row = db.get(BenchmarkRun, run_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True
