"""Small, side-effect-free helpers for local network discovery."""

from __future__ import annotations

import ipaddress
import socket


def discover_primary_lan_ipv4() -> str | None:
    """Return the IPv4 address used for the default route, without sending traffic.

    A UDP connect performs local route selection; it does not establish a
    connection or transmit packets. None is returned when no usable private
    interface can be identified.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            address = probe.getsockname()[0]
        parsed = ipaddress.ip_address(address)
        if parsed.version == 4 and parsed.is_private and not parsed.is_loopback and not parsed.is_link_local:
            return str(parsed)
    except (OSError, ValueError):
        return None
    return None
