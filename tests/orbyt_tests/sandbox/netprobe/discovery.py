"""The discovery protocols that announce a host's shares.

``mdns`` returns the records each mDNS responder on a link answers with;
``wsd`` the WS-Discovery endpoints that answer a probe, with what each
one's metadata names.
"""

import http.client
import socket
import struct
import time
import urllib.parse
import uuid
from typing import TYPE_CHECKING, cast
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from orbyt_tests.sandbox.netprobe import TIMEOUT, Seen
from orbyt_tests.sandbox.netprobe.dns import dns_answers, dns_query

if TYPE_CHECKING:
    from collections.abc import Iterator

# WS-Discovery multicast group, port, XML namespaces, and SOAP actions.
WSD_GROUP = "239.255.255.250"
WSD_PORT = 3702
WSD_NAMESPACES = frozendict(
    {
        "soap": "http://www.w3.org/2003/05/soap-envelope",
        "wsa": "http://schemas.xmlsoap.org/ws/2004/08/addressing",
        "wsd": "http://schemas.xmlsoap.org/ws/2005/04/discovery",
        "wsdp": "http://schemas.xmlsoap.org/ws/2006/02/devprof",
        "pub": "http://schemas.microsoft.com/windows/pub/2005/07",
    }
)
WSD_DISCOVERY = "urn:schemas-xmlsoap-org:ws:2005:04:discovery"
WSD_ACTION = "http://schemas.xmlsoap.org/ws/2005/04/discovery/"
WSD_GET = "http://schemas.xmlsoap.org/ws/2004/09/transfer/Get"
WSD_ANONYMOUS = "http://schemas.xmlsoap.org/ws/2004/08/addressing/role/anonymous"
# WS-Discovery stays link-local (TTL 1); mDNS uses hop limit 255
# per RFC 6762 section 11.
WSD_HOPS = 1
# mDNS multicast group and port.
MDNS_GROUP = "224.0.0.251"
MDNS_PORT = 5353
MDNS_HOPS = 255


def _wsd_envelope(action: str, to: str, body: str) -> bytes:
    """Return a WS-Discovery SOAP envelope with a fresh message ID."""
    namespaces = " ".join(
        f'xmlns:{prefix}="{uri}"' for prefix, uri in WSD_NAMESPACES.items()
    )
    return (
        f'<?xml version="1.0" encoding="utf-8"?><soap:Envelope {namespaces}>'
        f"<soap:Header><wsa:To>{to}</wsa:To><wsa:Action>{action}</wsa:Action>"
        f"<wsa:MessageID>urn:uuid:{uuid.uuid4()}</wsa:MessageID>"
        f"<wsa:ReplyTo><wsa:Address>{WSD_ANONYMOUS}</wsa:Address></wsa:ReplyTo>"
        f"</soap:Header><soap:Body>{body}</soap:Body></soap:Envelope>"
    ).encode()


def _wsd_metadata(xaddr: str, address: str) -> str | None:
    """Return the computer name advertised by WS-Discovery metadata."""
    url = urllib.parse.urlsplit(xaddr)
    connection = http.client.HTTPConnection(
        url.hostname or "", url.port or 80, timeout=TIMEOUT
    )
    try:
        connection.request(
            "POST",
            url.path,
            body=_wsd_envelope(WSD_GET, address, ""),
            headers={"Content-Type": "application/soap+xml"},
        )
        answer = connection.getresponse()
        # Trusted sandbox response from the router under test.
        root = ET.fromstring(answer.read())  # noqa: S314
    finally:
        connection.close()
    computer = root.find(".//pub:Computer", dict(WSD_NAMESPACES))
    return computer.text if computer is not None else None


def _multicast(interface: str, hops: int) -> socket.socket:
    """Return a UDP socket configured for multicast on ``interface``."""
    index = socket.if_nametoindex(interface)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(
            socket.IPPROTO_IP,
            socket.IP_MULTICAST_IF,
            struct.pack("@iii", 0, 0, index),
        )
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, hops)
    except BaseException:
        sock.close()
        raise
    return sock


def _datagrams(sock: socket.socket, timeout: float) -> Iterator[tuple[bytes, str]]:
    """Yield the datagrams ``sock`` gets in ``timeout``, and whence."""
    deadline = time.monotonic() + timeout
    while (left := deadline - time.monotonic()) > 0:
        sock.settimeout(left)
        try:
            data, sender = sock.recvfrom(65535)
        except TimeoutError:
            return
        yield data, str(sender[0])


def mdns(interface: str, name: str, kind: str, *, timeout: float = TIMEOUT) -> Seen:
    """Ask by mDNS on ``interface`` for ``name``'s ``kind`` records.

    The query is a one-shot one, from a port of its own, which each
    responder answers to that port (RFC 6762 section 6.7). Return the
    records that come within ``timeout``, by each responder's address.
    """
    found: dict[str, list[object]] = {}
    with _multicast(interface, MDNS_HOPS) as sock:
        sock.sendto(dns_query(name, kind, flags=0), (MDNS_GROUP, MDNS_PORT))
        for data, address in _datagrams(sock, timeout):
            answers = cast("list[object]", dns_answers(data, kind)["answers"])
            found.setdefault(address, []).extend(answers)
    return {"responders": found}


def _wsd_ask(
    interface: str, action: str, body: str, *, timeout: float
) -> dict[str, list[str]]:
    """Multicast a WS-Discovery request on ``interface``.

    Return the addresses each endpoint that matches within ``timeout``
    gives for its metadata, by the endpoint's own address, once though
    SOAP-over-UDP repeats its answer.
    """
    namespaces = dict(WSD_NAMESPACES)
    found: dict[str, list[str]] = {}
    with _multicast(interface, WSD_HOPS) as sock:
        sock.sendto(
            _wsd_envelope(WSD_ACTION + action, WSD_DISCOVERY, body),
            (WSD_GROUP, WSD_PORT),
        )
        for data, _ in _datagrams(sock, timeout):
            # The router under test's answer, read in the sandbox.
            root = ET.fromstring(data)  # noqa: S314
            for match in root.iterfind(f".//wsd:{action}Match", namespaces):
                address = match.findtext(
                    "wsa:EndpointReference/wsa:Address", "", namespaces
                )
                found[address] = match.findtext("wsd:XAddrs", "", namespaces).split()
    return found


def wsd(interface: str, types: str, *, timeout: float = TIMEOUT) -> Seen:
    """Probe for ``types`` on ``interface``, as Windows does.

    Return each endpoint that answers within ``timeout``: its address,
    where its metadata is, and the computer the metadata names. Where
    an endpoint's match leaves its metadata's addresses out, a Resolve
    asks for them, as Windows asks.
    """
    body = f"<wsd:Probe><wsd:Types>{types}</wsd:Types></wsd:Probe>"
    endpoints: list[Seen] = []
    for address, xaddrs in _wsd_ask(interface, "Probe", body, timeout=timeout).items():
        reference = f"<wsa:Address>{escape(address)}</wsa:Address>"
        resolve = f"<wsd:Resolve><wsa:EndpointReference>{reference}"
        resolve += "</wsa:EndpointReference></wsd:Resolve>"
        resolved = xaddrs or _wsd_ask(
            interface, "Resolve", resolve, timeout=timeout
        ).get(address, [])
        endpoints.append(
            {
                "address": address,
                "xaddrs": resolved,
                "computer": _wsd_metadata(resolved[0], address) if resolved else None,
            }
        )
    return {"endpoints": endpoints}
