"""The probes of a link itself.

``inject`` puts an Ethernet frame on a segment, bypassing routing (a
spoofed packet), and returns its size; ``solicit_prefix`` returns what a
DHCPv6 server offers for prefix delegation; ``solicit_router`` asks the
routers on a link for an advertisement, as a host does when it
attaches.
"""

import ipaddress
import os
import socket
import struct
import time

from orbyt_tests.sandbox.netprobe import TIMEOUT, Seen

DHCP6_SERVERS = "ff02::1:2"
ROUTERS = "ff02::2"
ROUTER_SOLICITATION = 133
DHCP6_OPTION = struct.Struct("!HH")
# DHCPv6 message types and option codes (RFC 8415) used by a Solicit.
SOLICIT, ADVERTISE = 1, 2
CLIENT_ID, ORO, ELAPSED_TIME, DNS_SERVERS, IA_PD, IA_PREFIX = 1, 6, 8, 23, 25, 26


def _checksum(data: bytes) -> int:
    """Return the RFC 1071 Internet checksum of ``data``."""
    padded = data + b"\0" * (len(data) % 2)
    total = int(sum(struct.unpack(f"!{len(padded) // 2}H", padded)))
    total = (total >> 16) + (total & 0xFFFF)
    return ~(total + (total >> 16)) & 0xFFFF


def inject(interface: str, mac: str, source: str, destination: str, port: int) -> Seen:
    """Send a raw IPv4/UDP frame to ``mac`` on ``interface``."""
    addresses = socket.inet_aton(source) + socket.inet_aton(destination)
    payload = b"spoofed"
    udp_header = struct.pack("!HHHH", 40000, port, 8 + len(payload), 0)
    pseudo = addresses + struct.pack(
        "!BBH", 0, socket.IPPROTO_UDP, len(udp_header) + len(payload)
    )
    udp_header = udp_header[:6] + struct.pack(
        "!H", _checksum(pseudo + udp_header + payload)
    )
    header = struct.pack(
        "!BBHHHBBH", 0x45, 0, 20 + len(udp_header) + len(payload), 0, 0, 64, 17, 0
    )
    header = header[:10] + struct.pack("!H", _checksum(header + addresses)) + addresses
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW) as sock:
        sock.bind((interface, 0))
        frame = (
            bytes.fromhex(mac.replace(":", "")) + sock.getsockname()[4] + b"\x08\x00"
        )
        sent = sock.send(frame + header + udp_header + payload)
    return {"size": sent}


def _dhcp6_options(data: bytes) -> dict[int, bytes]:
    options: dict[int, bytes] = {}
    offset = 0
    while offset + DHCP6_OPTION.size <= len(data):
        code, length = DHCP6_OPTION.unpack_from(data, offset)
        offset += DHCP6_OPTION.size
        options[code] = data[offset : offset + length]
        offset += length
    return options


def _dhcp6_option(code: int, data: bytes) -> bytes:
    return DHCP6_OPTION.pack(code, len(data)) + data


def solicit_prefix(interface: str) -> Seen:
    """Solicit a DHCPv6 IA_PD prefix on ``interface``."""
    duid = struct.pack(
        "!HH6s", 3, 1, bytes.fromhex("020000000001")
    )  # synthetic DUID-LL
    message = bytes([SOLICIT]) + os.urandom(3)
    message += _dhcp6_option(CLIENT_ID, duid)
    message += _dhcp6_option(ELAPSED_TIME, b"\0\0")
    message += _dhcp6_option(IA_PD, struct.pack("!III", 1, 0, 0))
    message += _dhcp6_option(ORO, struct.pack("!H", DNS_SERVERS))
    index = socket.if_nametoindex(interface)
    deadline = time.monotonic() + TIMEOUT * 2
    with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(
            socket.IPPROTO_IP,
            socket.IP_MULTICAST_IF,
            struct.pack("@iii", 0, 0, index),
        )
        sock.bind(("::", 546))
        sock.sendto(message, (DHCP6_SERVERS, 547, 0, index))
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            sock.settimeout(remaining)
            reply = sock.recv(65535)
            if reply[:4] == bytes([ADVERTISE]) + message[1:4]:
                break
    options = _dhcp6_options(reply[4:])
    prefix = _dhcp6_options(options[IA_PD][12:])[IA_PREFIX]
    servers = options.get(DNS_SERVERS, b"")
    return {
        "prefix": f"{ipaddress.IPv6Address(prefix[9:25])}/{prefix[8]}",
        "dns": [
            str(ipaddress.IPv6Address(servers[i : i + 16]))
            for i in range(0, len(servers), 16)
        ],
    }


def solicit_router(interface: str) -> Seen:
    """Send a Router Solicitation on ``interface`` (RFC 4861).

    A host does so when it attaches.
    """
    with socket.socket(socket.AF_INET6, socket.SOCK_RAW, socket.IPPROTO_ICMPV6) as sock:
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, 255)
        sock.sendto(
            bytes([ROUTER_SOLICITATION, 0, 0, 0, 0, 0, 0, 0]),
            (ROUTERS, 0, 0, socket.if_nametoindex(interface)),
        )
    return {"sent": ROUTERS}
