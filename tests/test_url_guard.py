"""Unit tests for SSRF protection and target URL validation guard."""

from __future__ import annotations

import pytest

from backend.services.url_guard import (
    DisallowedTargetError,
    UrlValidationError,
    validate_target_url,
)


def test_safe_local_targets_are_allowed() -> None:
    for path in ("/demo-target", "/demo-slow", "/health", "/demo-target?delay_ms=5"):
        validated = validate_target_url(path)
        assert validated.mode == "local_asgi"
        assert validated.normalized_url == path


def test_non_allowlisted_local_paths_are_blocked() -> None:
    for path in ("/api/benchmarks/run", "/api/runs", "/admin", "/static/app.js"):
        with pytest.raises(DisallowedTargetError):
            validate_target_url(path)


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://localhost:8000/demo-target",
        "http://sub.localhost/test",
        "http://127.0.0.1:8080/health",
        "http://10.0.0.1/internal",
        "http://172.16.5.4/metrics",
        "http://192.168.1.1/router",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]:8000/",
        "http://0.0.0.0:8000/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://service.internal/api",
        "file:///etc/passwd",
        "ftp://example.com/resource",
    ],
)
def test_ssrf_and_unsafe_targets_are_blocked(blocked_url: str) -> None:
    with pytest.raises(DisallowedTargetError):
        validate_target_url(blocked_url)


def test_dns_rebinding_to_private_ip_is_blocked() -> None:
    def fake_private_dns(_host: str, _port: int) -> list[str]:
        return ["10.24.0.12"]

    with pytest.raises(DisallowedTargetError):
        validate_target_url("https://public-looking.example.com/api", resolver=fake_private_dns)


def test_malformed_or_credentialed_urls_raise_validation_error() -> None:
    with pytest.raises(UrlValidationError):
        validate_target_url("   ")

    with pytest.raises(UrlValidationError):
        validate_target_url("http://user:secret@example.com/data")

    with pytest.raises(UrlValidationError):
        validate_target_url("https:///missing-host")


def test_public_url_with_public_dns_passes() -> None:
    def fake_public_dns(_host: str, _port: int) -> list[str]:
        return ["93.184.216.34"]

    validated = validate_target_url("https://example.com/status", resolver=fake_public_dns)
    assert validated.mode == "http"
    assert validated.normalized_url == "https://example.com/status"
