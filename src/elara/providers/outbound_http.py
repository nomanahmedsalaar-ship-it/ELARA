"""Outbound HTTP transport for administrator-configured model endpoints.

The transport pins each connection to an address resolved immediately before
connect, rejects sensitive non-routable destination classes, and revalidates
redirect URLs. Loopback and RFC1918/ULA destinations remain available for
self-hosted Ollama and private-LAN model servers.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPHandler,
    HTTPSHandler,
    OpenerDirector,
    Request,
    ProxyHandler,
    build_opener,
)

_DEFAULT_TIMEOUT = 180
_ALLOWED_PRIVATE_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)


def validate_endpoint_url(url: str) -> None:
    """Validate URL syntax; destination addresses are checked at connect time."""
    if not isinstance(url, str) or not url or any(ch.isspace() for ch in url):
        raise ValueError("Provider endpoint URL is invalid")
    try:
        parsed = urlsplit(url)
        # Accessing .port also validates malformed/out-of-range port values.
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Provider endpoint URL is invalid") from exc
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("Provider endpoint URL is invalid")


def _resolve_allowed(host: str, port: int, family: int, socktype: int, proto: int):
    try:
        records = socket.getaddrinfo(host, port, family, socktype, proto)
    except OSError as exc:
        raise URLError("Provider endpoint DNS resolution failed") from exc
    if not records:
        raise URLError("Provider endpoint did not resolve")
    checked = []
    for record in records:
        address = record[4][0]
        try:
            parsed = ipaddress.ip_address(address.split("%", 1)[0])
            if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped:
                parsed = parsed.ipv4_mapped
        except ValueError as exc:
            raise URLError("Provider endpoint resolved to an invalid address") from exc
        # Reject special-purpose ranges explicitly. Python's ipaddress
        # classifies some of these (notably link-local and unspecified IPv4)
        # as private, so checking only is_private would admit metadata IPs.
        is_allowed_private = any(
            parsed.version == network.version and parsed in network
            for network in _ALLOWED_PRIVATE_NETWORKS
        )
        if (
            parsed.is_link_local
            or parsed.is_multicast
            or parsed.is_unspecified
            or parsed.is_reserved
            or not (parsed.is_global or parsed.is_loopback or is_allowed_private)
        ):
            raise URLError("Provider endpoint resolved to a prohibited address")
        # Only RFC1918 IPv4 and IPv6 ULA private ranges are allowed. Other
        # special-purpose/non-global ranges (including metadata/link-local)
        # are rejected; loopback remains available for local model services.
        checked.append((record, address))
    return checked


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        records = _resolve_allowed(
            self.host.strip("[]"), self.port, socket.AF_UNSPEC, socket.SOCK_STREAM, 0
        )
        last_error = None
        for _record, address in records:
            try:
                self.sock = socket.create_connection(
                    (address, self.port), self.timeout, self.source_address
                )
                return
            except OSError as exc:
                last_error = exc
        raise OSError("Could not connect to provider endpoint") from last_error


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        records = _resolve_allowed(
            self.host.strip("[]"), self.port, socket.AF_UNSPEC, socket.SOCK_STREAM, 0
        )
        last_error = None
        for record, address in records:
            try:
                raw = socket.create_connection(
                    (address, self.port), self.timeout, self.source_address
                )
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host.strip("[]"))
                return
            except OSError as exc:
                last_error = exc
        raise OSError("Could not connect to provider endpoint") from last_error


class _ValidatedRedirectHandler(HTTPRedirectHandler):
    @staticmethod
    def _origin(url: str) -> tuple[str, str, int]:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        port = parsed.port or (443 if scheme == "https" else 80)
        return scheme, (parsed.hostname or "").lower(), port

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_endpoint_url(newurl)
        # Provider requests may carry bearer credentials. Refuse cross-origin
        # redirects rather than risk forwarding credentials or changing the
        # destination trust boundary.
        if self._origin(req.full_url) != self._origin(newurl):
            raise URLError("Cross-origin provider redirects are not allowed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _PinnedHTTPHandler(HTTPHandler):
    def http_open(self, req):
        validate_endpoint_url(req.full_url)
        return self.do_open(_PinnedHTTPConnection, req)


class _PinnedHTTPSHandler(HTTPSHandler):
    def https_open(self, req):
        validate_endpoint_url(req.full_url)
        return self.do_open(_PinnedHTTPSConnection, req, context=self._context)


def build_provider_opener() -> OpenerDirector:
    """Create an opener that ignores ambient proxies and pins destination IPs."""
    return build_opener(
        # Disable environment proxy routing so the checked destination is the
        # destination actually contacted by the socket.
        ProxyHandler({}),
        _ValidatedRedirectHandler(),
        _PinnedHTTPHandler(),
        _PinnedHTTPSHandler(context=ssl.create_default_context()),
    )


def urlopen(request: Request | str, timeout: int | float = _DEFAULT_TIMEOUT):
    """Open a provider request through the validated, IP-pinned transport."""
    url = request.full_url if isinstance(request, Request) else request
    validate_endpoint_url(url)
    return build_provider_opener().open(request, timeout=timeout)
