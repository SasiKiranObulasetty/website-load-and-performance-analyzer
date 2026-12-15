"""Report generation in JSON, CSV, and Markdown formats."""

from __future__ import annotations

import csv
import io
import json

from backend.models import BenchmarkRunResponse


def export_run_as_json(run: BenchmarkRunResponse) -> str:
    """Serialize a benchmark run to formatted JSON."""
    return json.dumps(run.model_dump(mode="json"), indent=2)


def export_run_as_csv(run: BenchmarkRunResponse) -> str:
    """Serialize a benchmark run summary into a clean single-row CSV report."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "run_id",
            "name",
            "target_url",
            "target_mode",
            "method",
            "total_requests",
            "concurrency",
            "timeout_seconds",
            "completed_requests",
            "success_count",
            "error_count",
            "error_rate_pct",
            "total_duration_ms",
            "rps",
            "min_latency_ms",
            "avg_latency_ms",
            "p50_latency_ms",
            "p95_latency_ms",
            "p99_latency_ms",
            "max_latency_ms",
            "sla_passed",
            "status_distribution",
            "created_at",
        ]
    )
    writer.writerow(
        [
            run.id,
            run.name,
            run.target_url,
            run.target_mode,
            run.method,
            run.total_requests,
            run.concurrency,
            run.timeout_seconds,
            run.completed_requests,
            run.success_count,
            run.error_count,
            run.error_rate_pct,
            run.total_duration_ms,
            run.rps,
            run.min_latency_ms,
            run.avg_latency_ms,
            run.p50_latency_ms,
            run.p95_latency_ms,
            run.p99_latency_ms,
            run.max_latency_ms,
            run.sla_passed,
            json.dumps(run.status_distribution, sort_keys=True),
            run.created_at.isoformat(),
        ]
    )
    return output.getvalue()


def export_run_as_markdown(run: BenchmarkRunResponse) -> str:
    """Generate a human-readable Markdown performance report."""
    verdict = "PASS" if run.sla_passed else "FAIL"
    lines = [
        f"# Performance Benchmark Report — Run #{run.id}: {run.name}",
        "",
        f"- **SLA Verdict:** `{verdict}`",
        f"- **Target:** `{run.method} {run.target_url}` (`{run.target_mode}`)",
        f"- **Load Profile:** `{run.total_requests}` requests @ concurrency `{run.concurrency}` (timeout `{run.timeout_seconds}s`)",
        f"- **Executed At (UTC):** `{run.created_at.isoformat()}`",
        "",
        "## Throughput & Reliability Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Completed Requests | {run.completed_requests} / {run.total_requests} |",
        f"| Successful (HTTP < 400) | {run.success_count} |",
        f"| Errors | {run.error_count} ({run.error_rate_pct:.2f}%) |",
        f"| Total Duration | {run.total_duration_ms:.2f} ms |",
        f"| Throughput (RPS) | {run.rps:.2f} req/s |",
        "",
        "## Latency Percentiles (ms)",
        "",
        "| Min | Avg | p50 (Median) | p95 | p99 | Max |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
        (
            f"| {run.min_latency_ms:.2f} | {run.avg_latency_ms:.2f} | {run.p50_latency_ms:.2f} "
            f"| {run.p95_latency_ms:.2f} | {run.p99_latency_ms:.2f} | {run.max_latency_ms:.2f} |"
        ),
        "",
        "## SLA Checks",
        "",
        "| Check | Threshold | Actual | Status |",
        "| --- | --- | --- | --- |",
    ]
    for check in run.sla_checks:
        status_label = "PASS" if check.passed else "FAIL"
        lines.append(
            f"| `{check.metric}` | {check.threshold} | {check.actual} | **{status_label}** |"
        )

    lines.extend(["", "## Status Code Distribution", ""])
    if run.status_distribution:
        lines.append("| Status / Outcome | Count |")
        lines.append("| --- | ---: |")
        for code, count in run.status_distribution.items():
            lines.append(f"| `{code}` | {count} |")
    else:
        lines.append("_No responses recorded._")

    if run.error_samples:
        lines.extend(["", "## Sample Errors", ""])
        for sample in run.error_samples:
            lines.append(f"- `{sample}`")

    lines.append("")
    return "\n".join(lines)
