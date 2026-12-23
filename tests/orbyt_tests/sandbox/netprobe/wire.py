"""What the probes' server and its clients share of the wire."""

import ipaddress
import socket
import struct

# A download's block, and how long one may take: megabytes through an
# emulated router.
BULK_BLOCK = 65536
BULK_TIMEOUT = 120.0
# An ESP packet's SPI and sequence number.
ESP_HEADER = struct.Struct("!II")


def family_of(host: str) -> socket.AddressFamily:
    """Return the address family of ``host``, an address."""
    v6 = isinstance(ipaddress.ip_address(host), ipaddress.IPv6Address)
    return socket.AF_INET6 if v6 else socket.AF_INET


def esp_payload(sock: socket.socket, packet: bytes) -> bytes:
    """Return a raw socket's ESP packet, from its SPI on.

    Raw IPv4 sockets deliver the IP header before it, raw IPv6 none.
    """
    return packet[(packet[0] & 0x0F) * 4 :] if sock.family == socket.AF_INET else packet
