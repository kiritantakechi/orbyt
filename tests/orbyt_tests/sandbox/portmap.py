"""portmap: the clients that ask a router for a public port.

They ask as LAN hosts do, each command printing one JSON object:

- ``natpmp-address`` and ``natpmp-map`` speak NAT-PMP (RFC 6886) to a
  gateway's UDP port 5351: the external address, and a mapping of a
  public port to one of the asking host's own;
- ``pcp-map`` asks for the same by PCP (RFC 6887), on the same port,
  over IPv4 or IPv6;
- ``igd-find`` looks for an Internet Gateway Device by SSDP and reads
  its description; ``igd-address``, ``igd-add`` and ``igd-delete`` call
  its WAN connection service by SOAP (UPnP IGD): the external address,
  a mapping to a host's port, and its removal.

A gateway that does not answer is reported, not raised: ``answered``
is false, as it is for a search that finds no device.
"""

import argparse
import contextlib
import http.client
import ipaddress
import json
import os
import re
import socket
import struct
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlsplit
from xml.sax.saxutils import escape

if TYPE_CHECKING:
    from collections.abc import Mapping as Arguments

type Seen = dict[str, object]

PORT = 5351
# How often a request is sent, and how long each answer is waited for.
ATTEMPTS = 3
WAIT = 2.0
PROTOCOLS = frozendict({"udp": socket.IPPROTO_UDP, "tcp": socket.IPPROTO_TCP})

# NAT-PMP: a request is its version, 0, and an opcode: 0 asks for the
# external address, 1 maps UDP and 2 TCP. An answer's opcode is the
# request's plus 128.
NATPMP_VERSION = 0
NATPMP_ADDRESS = 0
NATPMP_OPCODES = frozendict({"udp": 1, "tcp": 2})
NATPMP_ANSWERED = 128
# Version, opcode, reserved, internal port, external port, lifetime.
NATPMP_MAP = struct.Struct("!BBHHHI")
# Version, opcode, result, seconds since the gateway's start.
NATPMP_HEAD = struct.Struct("!BBHI")
# Internal port, external port, lifetime.
NATPMP_MAPPED = struct.Struct("!HHI")

# PCP: version 2, the MAP opcode, and the bit that marks an answer.
PCP_VERSION = 2
PCP_MAP = 1
PCP_ANSWERED = 0x80
PCP_NONCE = 12
# Version, opcode, reserved, lifetime, the client's address.
PCP_HEAD = struct.Struct("!BBHI16s")
# Version, opcode, reserved, result, lifetime, epoch, reserved.
PCP_ANSWER = struct.Struct("!BBBBII12s")
# Nonce, protocol, reserved, internal port, external port and address.
PCP_MAPPING = struct.Struct(f"!{PCP_NONCE}sB3sHH16s")

# UPnP: where a search goes, what it asks for, and the services of a
# gateway that map ports.
SSDP = ("239.255.255.250", 1900)
GATEWAY = "urn:schemas-upnp-org:device:InternetGatewayDevice:1"
SERVICE = re.compile(
    r"<service>.*?<serviceType>\s*"
    r"(urn:schemas-upnp-org:service:WAN(?:IP|PPP)Connection:\d)"
    r"\s*</serviceType>.*?<controlURL>\s*([^<\s]+)\s*</controlURL>.*?</service>",
    re.DOTALL,
)
LOCATION = re.compile(rb"^location:\s*(\S+)\s*$", re.IGNORECASE | re.MULTILINE)
SOAP_VALUE = re.compile(r"<(New\w+)>([^<]*)</\1>")
SOAP_ERROR = re.compile(r"<errorCode>\s*(\d+)\s*</errorCode>")


@dataclass(frozen=True, slots=True)
class Mapping:
    """A mapping to ask for: a host's port, and the public one wanted.

    A lifetime of 0 removes the mapping.
    """

    protocol: str
    internal: int
    external: int = 0
    lifetime: int = 3600


def _ask(gateway: str, request: bytes) -> tuple[bytes, str] | None:
    """Send ``request`` to the gateway's port; return its answer.

    With the answer comes the address the request left from, which PCP
    names in the request itself.
    """
    family = socket.AF_INET6 if ":" in gateway else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.settimeout(WAIT)
        sock.connect((gateway, PORT))
        for _ in range(ATTEMPTS):
            sock.send(request)
            # A port nothing listens on answers with an ICMP error.
            with contextlib.suppress(TimeoutError, ConnectionRefusedError):
                return sock.recv(1100), str(sock.getsockname()[0])
    return None


def _own_address(gateway: str) -> str:
    """Return the address a datagram to ``gateway`` leaves from."""
    family = socket.AF_INET6 if ":" in gateway else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.connect((gateway, PORT))
        return str(sock.getsockname()[0])


def natpmp_request(mapping: Mapping | None) -> bytes:
    """Return a NAT-PMP request: a mapping, or the external address."""
    if mapping is None:
        return bytes([NATPMP_VERSION, NATPMP_ADDRESS])
    return NATPMP_MAP.pack(
        NATPMP_VERSION,
        NATPMP_OPCODES[mapping.protocol],
        0,
        mapping.internal,
        mapping.external,
        mapping.lifetime,
    )


def natpmp_answer(message: bytes) -> Seen:
    """Read a NAT-PMP answer: its result, and what it gives."""
    _, opcode, result, _ = NATPMP_HEAD.unpack_from(message)
    seen: Seen = {"answered": True, "result": result}
    rest = message[NATPMP_HEAD.size :]
    if opcode == NATPMP_ANSWERED + NATPMP_ADDRESS:
        if len(rest) >= len(b"1234"):
            seen["address"] = str(ipaddress.IPv4Address(rest[:4]))
    elif len(rest) >= NATPMP_MAPPED.size:
        internal, external, lifetime = NATPMP_MAPPED.unpack_from(rest)
        seen |= {"internal": internal, "external": external, "lifetime": lifetime}
    return seen


def natpmp(gateway: str, mapping: Mapping | None) -> Seen:
    """Ask a gateway by NAT-PMP; return what it answered."""
    answered = _ask(gateway, natpmp_request(mapping))
    return natpmp_answer(answered[0]) if answered else {"answered": False}


def _wide(address: str) -> bytes:
    """Return an address as PCP writes it: IPv6, IPv4 mapped into it."""
    parsed = ipaddress.ip_address(address)
    if isinstance(parsed, ipaddress.IPv4Address):
        parsed = ipaddress.IPv6Address(f"::ffff:{parsed}")
    return parsed.packed


def _narrow(packed: bytes) -> str:
    """Return a PCP address as text, IPv4 for one mapped into IPv6."""
    parsed = ipaddress.IPv6Address(packed)
    return str(parsed.ipv4_mapped or parsed)


def pcp_request(client: str, mapping: Mapping, nonce: bytes) -> bytes:
    """Return a PCP MAP request from ``client`` for ``mapping``."""
    return PCP_HEAD.pack(
        PCP_VERSION, PCP_MAP, 0, mapping.lifetime, _wide(client)
    ) + PCP_MAPPING.pack(
        nonce,
        PROTOCOLS[mapping.protocol],
        bytes(3),
        mapping.internal,
        mapping.external,
        bytes(16),
    )


def pcp_answer(message: bytes) -> Seen:
    """Read a PCP answer: its result, and the mapping it gives."""
    _, opcode, _, result, lifetime, _, _ = PCP_ANSWER.unpack_from(message)
    seen: Seen = {"answered": True, "result": result, "lifetime": lifetime}
    rest = message[PCP_ANSWER.size :]
    if opcode == PCP_ANSWERED | PCP_MAP and len(rest) >= PCP_MAPPING.size:
        nonce, _, _, internal, external, address = PCP_MAPPING.unpack_from(rest)
        seen |= {
            "nonce": nonce.hex(),
            "internal": internal,
            "external": external,
            "address": _narrow(address),
        }
    return seen


def pcp(gateway: str, mapping: Mapping) -> Seen:
    """Ask a gateway by PCP for ``mapping``; return what it answered."""
    nonce = os.urandom(PCP_NONCE)
    request = pcp_request(_own_address(gateway), mapping, nonce)
    answered = _ask(gateway, request)
    if answered is None:
        return {"answered": False}
    seen = pcp_answer(answered[0])
    return seen | {"own": seen.get("nonce") == nonce.hex()}


def ssdp_search(target: str = GATEWAY) -> bytes:
    """Return the search a control point sends for ``target``."""
    return (
        f"M-SEARCH * HTTP/1.1\r\nHOST: {SSDP[0]}:{SSDP[1]}\r\n"
        f'MAN: "ssdp:discover"\r\nMX: 1\r\nST: {target}\r\n\r\n'
    ).encode()


def ssdp_location(answer: bytes) -> str | None:
    """Return where a search's answer says the description is."""
    found = LOCATION.search(answer)
    return bytes(found.group(1)).decode() if found else None


def igd_control(description: str) -> tuple[str, str] | None:
    """Return a gateway's port-mapping service and its control URL."""
    found = SERVICE.search(description)
    return (str(found.group(1)), str(found.group(2))) if found else None


def soap_request(service: str, action: str, arguments: Arguments[str, object]) -> bytes:
    """Return the envelope that calls ``action`` of ``service``."""
    values = "".join(
        f"<{name}>{escape(str(value))}</{name}>" for name, value in arguments.items()
    )
    return (
        '<?xml version="1.0"?>\r\n'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"'
        ' s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
        f'<u:{action} xmlns:u="{service}">{values}</u:{action}>'
        "</s:Body></s:Envelope>\r\n"
    ).encode()


def soap_answer(status: int, body: str) -> Seen:
    """Read a SOAP answer: its status, values and UPnP error code."""
    seen: Seen = {"answered": True, "status": status}
    seen |= dict(SOAP_VALUE.findall(body))
    if error := SOAP_ERROR.search(body):
        seen["error"] = int(error.group(1))
    return seen


def _fetch(url: str, *, body: bytes = b"", action: str = "") -> tuple[int, str]:
    """GET ``url``, or POST a SOAP ``action``; return the answer."""
    parts = urlsplit(url)
    asked = http.client.HTTPConnection(parts.netloc, timeout=WAIT * ATTEMPTS)
    try:
        if action:
            headers = {
                "Content-Type": 'text/xml; charset="utf-8"',
                "SOAPAction": action,
            }
            asked.request("POST", parts.path, body=body, headers=headers)
        else:
            asked.request("GET", parts.path)
        answer = asked.getresponse()
        return answer.status, answer.read().decode(errors="replace")
    finally:
        asked.close()


def igd_find() -> tuple[str, str] | None:
    """Search the link for a gateway: its service and control URL."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(WAIT)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        location = None
        for _ in range(ATTEMPTS):
            sock.sendto(ssdp_search(), SSDP)
            with contextlib.suppress(TimeoutError):
                location = ssdp_location(sock.recv(2048))
            if location is not None:
                break
    if location is None:
        return None
    control = igd_control(_fetch(location)[1])
    return (control[0], urljoin(location, control[1])) if control else None


def igd(action: str, arguments: Arguments[str, object]) -> Seen:
    """Call ``action`` of the link's gateway; return its answer."""
    found = igd_find()
    if found is None:
        return {"answered": False}
    service, control = found
    status, body = _fetch(
        control,
        body=soap_request(service, action, arguments),
        action=f'"{service}#{action}"',
    )
    return soap_answer(status, body) | {"service": service}


def _mapping(args: argparse.Namespace) -> Mapping:
    return Mapping(args.protocol, args.internal, args.external, args.lifetime)


def _igd_arguments(args: argparse.Namespace) -> dict[str, object]:
    """Return AddPortMapping's arguments, in the service's order."""
    return {
        "NewRemoteHost": "",
        "NewExternalPort": args.external,
        "NewProtocol": args.protocol.upper(),
        "NewInternalPort": args.internal,
        "NewInternalClient": args.client,
        "NewEnabled": 1,
        "NewPortMappingDescription": args.description,
        "NewLeaseDuration": args.lifetime,
    }


def main() -> None:
    """Command line: one client's request, its answer as JSON."""
    parser = argparse.ArgumentParser(
        prog="portmap", description=__doc__.splitlines()[0]
    )
    commands = parser.add_subparsers(required=True)

    def mapped(name: str, *, gateway: bool) -> argparse.ArgumentParser:
        sub = commands.add_parser(name)
        if gateway:
            sub.add_argument("gateway")
        sub.add_argument("--protocol", choices=sorted(PROTOCOLS), default="tcp")
        sub.add_argument("--internal", type=int, default=0)
        sub.add_argument("--external", type=int, default=0)
        sub.add_argument("--lifetime", type=int, default=3600)
        return sub

    sub = commands.add_parser("natpmp-address")
    sub.add_argument("gateway")
    sub.set_defaults(run=lambda a: natpmp(a.gateway, None))
    mapped("natpmp-map", gateway=True).set_defaults(
        run=lambda a: natpmp(a.gateway, _mapping(a))
    )
    mapped("pcp-map", gateway=True).set_defaults(
        run=lambda a: pcp(a.gateway, _mapping(a))
    )
    commands.add_parser("igd-find").set_defaults(
        run=lambda _: dict(zip(("service", "control"), igd_find() or (), strict=False))
    )
    commands.add_parser("igd-address").set_defaults(
        run=lambda _: igd("GetExternalIPAddress", {})
    )
    sub = mapped("igd-add", gateway=False)
    sub.add_argument("--client", required=True)
    sub.add_argument("--description", default="orbyt test")
    sub.set_defaults(run=lambda a: igd("AddPortMapping", _igd_arguments(a)))
    mapped("igd-delete", gateway=False).set_defaults(
        run=lambda a: igd(
            "DeletePortMapping",
            {
                "NewRemoteHost": "",
                "NewExternalPort": a.external,
                "NewProtocol": a.protocol.upper(),
            },
        )
    )
    args = parser.parse_args()
    json.dump(args.run(args), sys.stdout)


if __name__ == "__main__":
    main()
