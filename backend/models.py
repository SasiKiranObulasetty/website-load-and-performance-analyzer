"""SQLAlchemy ORM models and Pydantic schemas for benchmark runs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.db import Base

HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]


class BenchmarkRun(Base):
    """Persisted benchmark execution summary and computed metrics."""

    __tablename__ = "benchmark_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="Benchmark Run")
    target_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    target_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="http")
    method: Mapped[str] = mapped_column(String(16), nullable=False, default="GET")
    total_requests: Mapped[int] = mapped_column(Integer, nullable=False)
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False)
    timeout_seconds: Mapped[float] = mapped_column(Float, nullable=False)

    completed_requests: Mapped[int] = mapped_column(Integer, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, nullable=False)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False)
    error_rate_pct: Mapped[float] = mapped_column(Float, nullable=False)

    total_duration_ms: Mapped[float] = mapped_column(Float, nullable=False)
    rps: Mapped[float] = mapped_column(Float, nullable=False)

    min_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    avg_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p50_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p95_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p99_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    max_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)

    status_distribution_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error_samples_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    sla_config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    sla_details_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    sla_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class SlaConfig(BaseModel):
    """Service Level Agreement thresholds evaluated against benchmark metrics."""

    max_p95_ms: float = Field(default=500.0, gt=0, le=60000.0)
    max_error_rate_pct: float = Field(default=5.0, ge=0.0, le=100.0)
    min_rps: float = Field(default=5.0, ge=0.0, le=1000000.0)


class SlaCheckResult(BaseModel):
    """Result of an individual SLA assertion."""

    metric: str
    threshold: str
    actual: str
    passed: bool


class LoadTestRequest(BaseModel):
    """Input payload for running an asynchronous load benchmark."""

    name: str = Field(default="Ad-hoc Benchmark", min_length=1, max_length=120)
    target_url: str = Field(min_length=1, max_length=2048)
    method: HttpMethod = Field(default="GET")
    total_requests: int = Field(default=50, ge=1, le=5000)
    concurrency: int = Field(default=10, ge=1, le=200)
    timeout_seconds: float = Field(default=5.0, gt=0.05, le=30.0)
    headers: dict[str, str] = Field(default_factory=dict)
    body: str | None = Field(default=None, max_length=65536)
    sla: SlaConfig = Field(default_factory=SlaConfig)

    @field_validator("name", "target_url")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Value must not be blank.")
        return cleaned

    @field_validator("headers")
    @classmethod
    def validate_headers(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 30:
            raise ValueError("A maximum of 30 custom headers is supported.")
        cleaned: dict[str, str] = {}
        for k, v in value.items():
            key = k.strip()
            if not key or "\n" in key or "\r" in key or "\n" in v or "\r" in v:
                raise ValueError("Invalid header name or value.")
            cleaned[key] = v
        return cleaned


class BenchmarkRunResponse(BaseModel):
    """Serialized benchmark run returned by the REST API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    target_url: str
    target_mode: str
    method: str
    total_requests: int
    concurrency: int
    timeout_seconds: float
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
    sla: SlaConfig
    sla_checks: list[SlaCheckResult]
    sla_passed: bool
    created_at: datetime

    @classmethod
    def from_orm_run(cls, run: BenchmarkRun) -> BenchmarkRunResponse:
        """Convert a SQLAlchemy BenchmarkRun ORM row into an API response model."""
        status_dist: dict[str, int] = json.loads(run.status_distribution_json or "{}")
        error_samples: list[str] = json.loads(run.error_samples_json or "[]")
        sla_raw: dict[str, Any] = json.loads(run.sla_config_json or "{}")
        checks_raw: list[dict[str, Any]] = json.loads(run.sla_details_json or "[]")
        return cls(
            id=run.id,
            name=run.name,
            target_url=run.target_url,
            target_mode=run.target_mode,
            method=run.method,
            total_requests=run.total_requests,
            concurrency=run.concurrency,
            timeout_seconds=run.timeout_seconds,
            completed_requests=run.completed_requests,
            success_count=run.success_count,
            error_count=run.error_count,
            error_rate_pct=run.error_rate_pct,
            total_duration_ms=run.total_duration_ms,
            rps=run.rps,
            min_latency_ms=run.min_latency_ms,
            avg_latency_ms=run.avg_latency_ms,
            p50_latency_ms=run.p50_latency_ms,
            p95_latency_ms=run.p95_latency_ms,
            p99_latency_ms=run.p99_latency_ms,
            max_latency_ms=run.max_latency_ms,
            status_distribution=status_dist,
            error_samples=error_samples,
            sla=SlaConfig(**sla_raw) if sla_raw else SlaConfig(),
            sla_checks=[SlaCheckResult(**item) for item in checks_raw],
            sla_passed=run.sla_passed,
            created_at=run.created_at,
        )
