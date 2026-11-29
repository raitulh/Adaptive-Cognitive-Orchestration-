from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from aco.errors import SecurityError

_BLOCKED_HOSTS = frozenset({
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
})


def _is_unsafe_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_outbound_url(url: str, *, allow_private: bool = False) -> str:
    """Validate an outbound HTTP/HTTPS URL against SSRF targets."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise SecurityError("Only http and https URLs are permitted")
    if not parsed.hostname:
        raise SecurityError("URL must include a hostname")
    if parsed.username or parsed.password:
        raise SecurityError("Embedded credentials in URLs are not permitted")
    host = parsed.hostname.lower().rstrip(".")
    if not allow_private and host in _BLOCKED_HOSTS:
        raise SecurityError(f"Blocked internal/metadata hostname: {host}")

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if not allow_private and _is_unsafe_ip(ip_literal):
            raise SecurityError(f"Blocked non-public IP destination: {host}")
        return url

    if allow_private:
        return url

    try:
        resolved = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SecurityError(f"Unable to resolve destination host '{host}': {exc}") from exc

    if not resolved:
        raise SecurityError(f"Destination host '{host}' resolved to no addresses")

    for _, _, _, _, sockaddr in resolved:
        ip_text = str(sockaddr[0])
        try:
            ip_obj = ipaddress.ip_address(ip_text.split("%")[0])
        except ValueError as exc:
            raise SecurityError(f"Invalid resolved IP address '{ip_text}'") from exc
        if _is_unsafe_ip(ip_obj):
            raise SecurityError(f"Destination host '{host}' resolved to restricted IP {ip_obj}")
    return url


async def validate_outbound_url_async(url: str, *, allow_private: bool = False) -> str:
    """Non-blocking SSRF validation safe to call inside asyncio workers and API handlers."""
    return await asyncio.to_thread(validate_outbound_url, url, allow_private=allow_private)


def build_ssrf_safe_async_client(
    *,
    allow_private: bool = False,
    timeout: float = 15.0,
) -> httpx.AsyncClient:
    """Create an httpx.AsyncClient that forbids redirects and re-checks SSRF at dispatch time."""

    async def _guard_request(request: httpx.Request) -> None:
        await validate_outbound_url_async(str(request.url), allow_private=allow_private)

    return httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=False,
        event_hooks={"request": [_guard_request]},
    )
