from __future__ import annotations

import socket
from urllib.error import URLError
from urllib.request import Request

import pytest

from elara.providers import outbound_http


def _record(address: str):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, 443))


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.test/model",
        "http:///missing-host",
        "http://user:password@example.test/v1",
        "http://example.test:99999/v1",
        "http://example.test/path#fragment",
        "http://example.test/has space",
    ],
)
def test_provider_endpoint_rejects_invalid_urls(url: str) -> None:
    with pytest.raises(ValueError, match="Provider endpoint URL is invalid"):
        outbound_http.validate_endpoint_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434",
        "http://192.168.1.20:9000/v1",
        "http://[::1]:11434",
        "https://api.example.test/v1",
    ],
)
def test_provider_endpoint_accepts_local_and_public_http_urls(url: str) -> None:
    outbound_http.validate_endpoint_url(url)


@pytest.mark.parametrize("address", ["169.254.169.254", "fe80::1", "0.0.0.0", "224.0.0.1"])
def test_dns_resolution_rejects_sensitive_destination_classes(
    monkeypatch, address: str
) -> None:
    monkeypatch.setattr(
        outbound_http.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [_record(address)],
    )
    with pytest.raises(URLError, match="prohibited address"):
        outbound_http._resolve_allowed(
            "provider.example.test", 443, socket.AF_UNSPEC, socket.SOCK_STREAM, 0
        )


def test_dns_resolution_allows_loopback_and_private_lan(monkeypatch) -> None:
    for address in ("127.0.0.1", "192.168.1.3", "fd00::10"):
        monkeypatch.setattr(
            outbound_http.socket,
            "getaddrinfo",
            lambda *_args, _address=address, **_kwargs: [_record(_address)],
        )
        assert outbound_http._resolve_allowed(
            "ollama.local", 11434, socket.AF_UNSPEC, socket.SOCK_STREAM, 0
        )


def test_connection_uses_resolved_ip_instead_of_resolving_hostname_again(monkeypatch) -> None:
    calls = {}
    monkeypatch.setattr(
        outbound_http.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [_record("192.168.1.3")],
    )

    class FakeSocket:
        pass

    def fake_create_connection(address, timeout, source_address):
        calls["address"] = address
        return FakeSocket()

    monkeypatch.setattr(outbound_http.socket, "create_connection", fake_create_connection)
    connection = outbound_http._PinnedHTTPConnection("ollama.local", 11434, timeout=5)
    connection.connect()

    assert calls["address"] == ("192.168.1.3", 11434)
    assert connection.sock is not None


def test_redirect_rejects_non_http_schemes_before_following() -> None:
    handler = outbound_http._ValidatedRedirectHandler()
    with pytest.raises(ValueError, match="Provider endpoint URL is invalid"):
        handler.redirect_request(
            Request("https://api.example.test/v1"),
            None,
            302,
            "Found",
            {},
            "file:///etc/passwd",
        )


def test_redirect_rejects_cross_origin_destination_and_credentials_leak():
    handler = outbound_http._ValidatedRedirectHandler()
    request = Request(
        "https://api.example.test/v1/chat/completions",
        headers={"Authorization": "Bearer secret"},
    )
    with pytest.raises(URLError, match="Cross-origin provider redirects"):
        handler.redirect_request(
            request,
            None,
            302,
            "Found",
            {},
            "https://attacker.example.test/collect",
        )


def test_redirect_allows_same_origin_path_change():
    handler = outbound_http._ValidatedRedirectHandler()
    request = Request("https://api.example.test/v1/chat/completions")
    redirected = handler.redirect_request(
        request,
        None,
        302,
        "Found",
        {},
        "https://api.example.test/v1/region",
    )
    assert redirected.full_url == "https://api.example.test/v1/region"


@pytest.mark.parametrize(
    "address",
    [
        "192.0.2.1",
        "198.51.100.10",
        "203.0.113.10",
        "100.64.0.1",
        "2001:db8::1",
    ],
)
def test_dns_resolution_rejects_non_lan_special_ranges(monkeypatch, address: str) -> None:
    monkeypatch.setattr(
        outbound_http.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [_record(address)],
    )
    with pytest.raises(URLError, match="prohibited address"):
        outbound_http._resolve_allowed(
            "provider.example.test", 443, socket.AF_UNSPEC, socket.SOCK_STREAM, 0
        )


@pytest.mark.parametrize("address", ["8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"])
def test_dns_resolution_allows_public_provider_addresses(monkeypatch, address: str) -> None:
    monkeypatch.setattr(
        outbound_http.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [_record(address)],
    )
    assert outbound_http._resolve_allowed(
        "provider.example.test", 443, socket.AF_UNSPEC, socket.SOCK_STREAM, 0
    )
