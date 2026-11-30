"""Pinned HTTPS origins.

Host match is exact. A pin for delhi.gov.in does not allow evil.delhi.gov.in
or delhi.gov.in.evil.com. There is no wildcard and no substring match.
"""

import ipaddress
from collections.abc import Sequence
from urllib.parse import urlparse

from app.security.errors import PolicyDenied

_BLOCKED_HOSTS = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata",
        "metadata.google.internal",
    }
)


def assert_pinned_https_origin(url: str, pinned_origins: Sequence[str]) -> str:
    """Return the normalized origin when the URL is one of the pinned sites."""
    if not pinned_origins:
        raise PolicyDenied("origin_not_pinned", "No official origin is pinned for this action.")
    host, port = _https_host_and_port(url)
    allowed = {_pinned_host_and_port(origin) for origin in pinned_origins}
    if (host, port) not in allowed:
        raise PolicyDenied("origin_not_pinned", "This URL is outside the pinned official origin.")
    if port == 443:
        return f"https://{host}"
    return f"https://{host}:{port}"


def assert_resolved_addresses_public(addresses: Sequence[str]) -> None:
    """Check DNS answers before a server-side fetch connects.

    Call this after resolution and again immediately before connect. A hostname
    that passed the pin can still resolve to a loopback or metadata address.
    """
    if not addresses:
        raise PolicyDenied("url_host_rejected", "The official host did not resolve.")
    for item in addresses:
        try:
            address = ipaddress.ip_address(item)
        except ValueError as exc:
            raise PolicyDenied(
                "url_host_rejected",
                "A resolved address must be an IP.",
            ) from exc
        _reject_address(address)


def _pinned_host_and_port(origin: str) -> tuple[str, int]:
    host, port = _https_host_and_port(origin)
    return host, port


def _https_host_and_port(url: str) -> tuple[str, int]:
    if not isinstance(url, str) or url.strip() != url or not url:
        raise PolicyDenied("url_rejected", "The URL is not a plain HTTPS URL.")
    parsed = urlparse(url)
    if parsed.username or parsed.password:
        raise PolicyDenied("url_rejected", "The URL must not carry credentials.")
    if parsed.scheme != "https":
        raise PolicyDenied("url_rejected", "The URL must use HTTPS.")
    if parsed.hostname is None:
        raise PolicyDenied("url_rejected", "The URL has no host.")
    host = parsed.hostname.lower().rstrip(".")
    _reject_host(host)
    port = 443 if parsed.port is None else parsed.port
    return host, port


def _reject_host(host: str) -> None:
    if ".." in host or host in _BLOCKED_HOSTS:
        raise PolicyDenied("url_host_rejected", "This host cannot be used.")
    if host.endswith(".local") or host.endswith(".localhost") or host.endswith(".internal"):
        raise PolicyDenied("url_host_rejected", "This host cannot be used.")
    if host.isdigit():
        raise PolicyDenied("url_host_rejected", "This host cannot be used.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return
    _reject_address(address)


def _reject_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or not address.is_global
    ):
        raise PolicyDenied("url_host_rejected", "This network address cannot be used.")
