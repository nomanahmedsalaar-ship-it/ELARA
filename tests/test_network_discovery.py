from elara.network import discover_primary_lan_ipv4


class _FakeSocket:
    def __init__(self, address="192.168.1.42", error=None):
        self.address = address
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def connect(self, _target):
        if self.error:
            raise self.error

    def getsockname(self):
        return (self.address, 12345)


def test_discovers_private_lan_address(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "socket", lambda *_args: _FakeSocket())
    assert discover_primary_lan_ipv4() == "192.168.1.42"


def test_ignores_loopback_address(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "socket", lambda *_args: _FakeSocket("127.0.0.1"))
    assert discover_primary_lan_ipv4() is None


def test_returns_none_when_network_route_is_unavailable(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "socket", lambda *_args: _FakeSocket(error=OSError("no route")))
    assert discover_primary_lan_ipv4() is None
