"""Host and URL validation guard to prevent SSRF and recursive self-targeting."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlparse

SAFE_LOCAL_TARGET_PATHS = frozenset({"/demo-target", "/demo-slow", "/health"})

BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata",
        "metadata.google.internal",
        "metadata.aws.internal",
    }
)

BLOCKED_HOSTNAME_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".arpa",
)


class UrlValidationError(ValueError):
    """Raised when the provided target URL is syntactically invalid."""


class DisallowedTargetError(PermissionError):
    """Raised when a target violates SSRF or local-endpoint safety policy."""


@dataclass(frozen=True)
class ValidatedTarget:
    """Result of target validation."""

    normalized_url: str
    mode: str  # "local_asgi" | "http"


ResolverFn = Callable[[str, int], list[str]]


def default_dns_resolver(hostname: str, port: int) -> list[str]:
    """Resolve a hostname to unique IP address strings."""
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ip_str = str(sockaddr[0]).split("%")[0]
            if ip_str not in addresses:
                addresses.append(ip_str)
    return addresses


def _is_unsafe_ip(ip_str: str) -> bool:
    """Return True if the IP belongs to any non-public or restricted range."""
    try:
        addr = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return True

    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    )


def validate_target_url(
    raw_url: str,
    *,
    allow_private_targets: bool = False,
    resolver: ResolverFn = default_dns_resolver,
) -> ValidatedTarget:
    """Validate and classify a benchmark target URL or safe local target path.

    Safe built-in demo paths (`/demo-target`, `/demo-slow`, `/health`) run over
    the in-process ASGI transport (`local_asgi`) so local benchmarking never
    opens external sockets or loops back recursively onto control-plane APIs.
    """
    target = raw_url.strip()
    if not target:
        raise UrlValidationError("Target URL must not be empty.")

    if target.startswith("/"):
        parsed_local = urlparse(target)
        if parsed_local.path not in SAFE_LOCAL_TARGET_PATHS:
            raise DisallowedTargetError(
                f"Local path '{parsed_local.path}' is not an allowed built-in benchmark target. "
                f"Allowed paths: {', '.join(sorted(SAFE_LOCAL_TARGET_PATHS))}."
            )
        return ValidatedTarget(normalized_url=target, mode="local_asgi")

    parsed = urlparse(target)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise DisallowedTargetError(
            f"Unsupported URL scheme '{parsed.scheme or 'none'}'. Only http, https, or built-in local paths are allowed."
        )

    if not parsed.netloc or not parsed.hostname:
        raise UrlValidationError("Target URL must include a valid hostname.")

    if parsed.username or parsed.password:
        raise UrlValidationError("Embedded credentials in target URL are not permitted.")

    hostname = parsed.hostname.lower().rstrip(".")
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)

    if not allow_private_targets:
        if hostname in BLOCKED_HOSTNAMES or hostname.endswith(BLOCKED_HOSTNAME_SUFFIXES):
            raise DisallowedTargetError(
                f"Target hostname '{hostname}' is blocked by SSRF protection policy."
            )

        # Check literal IP addresses first without invoking DNS.
        try:
            ipaddress.ip_address(hostname)
            is_literal_ip = True
        except ValueError:
            is_literal_ip = False

        if is_literal_ip:
            if _is_unsafe_ip(hostname):
                raise DisallowedTargetError(
                    f"Target IP '{hostname}' is in a private, loopback, or restricted range."
                )
        else:
            try:
                resolved_ips = resolver(hostname, port)
            except socket.gaierror as exc:
                raise UrlValidationError(f"Could not resolve hostname '{hostname}': {exc}") from exc

            if not resolved_ips:
                raise UrlValidationError(f"Hostname '{hostname}' did not resolve to any IP addresses.")

            for ip_addr in resolved_ips:
                if _is_unsafe_ip(ip_addr):
                    raise DisallowedTargetError(
                        f"Hostname '{hostname}' resolved to restricted IP '{ip_addr}'."
                    )

    return ValidatedTarget(normalized_url=target, mode="http")
