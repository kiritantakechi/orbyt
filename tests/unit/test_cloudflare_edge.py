"""Unit tests of the stand-in for Cloudflare's edge.

What it reads of a dial's first packet, the names the ISP's resolver
gives a tunnel's connector, and the contacts it records
(orbyt_tests.sandbox.cloudflare_edge).
"""

import contextlib
import ssl
from typing import TYPE_CHECKING, cast

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare_edge
from orbyt_tests.sandbox.cloudflare_edge import Contact, quic_version, server_name
from orbyt_tests.sandbox.internet import (
    CLOUDFLARE_EDGE,
    CLOUDFLARE_EDGE_PORT,
    CLOUDFLARE_EDGE_SERVICE,
)
from orbyt_tests.sandbox.isp import RESOLVER
from orbyt_tests.sandbox.topology import PROXY

if TYPE_CHECKING:
    from orbyt_tests.sandbox.net import Network

# The name cloudflared asks the edge for over HTTP/2.
NAME = "h2.cftunnel.com"
QUIC_1 = 1


def _client_hello(name: str) -> bytes:
    """Return the first record a TLS client sends for ``name``."""
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    client = ssl.create_default_context().wrap_bio(
        incoming, outgoing, server_hostname=name
    )
    with contextlib.suppress(ssl.SSLWantReadError):
        client.do_handshake()
    return outgoing.read()


def test_a_client_hello_s_server_name_is_read() -> None:
    hello = _client_hello(NAME)
    assert server_name(hello) == NAME
    # Cut short, and not a ClientHello at all.
    assert server_name(hello[:40]) is None
    assert server_name(b"GET / HTTP/1.0\r\n\r\n") is None
    assert server_name(b"") is None


def test_a_quic_long_header_s_version_is_read() -> None:
    initial = bytes([0xC3]) + QUIC_1.to_bytes(4) + bytes(1195)
    assert quic_version(initial) == QUIC_1
    # A short header, and a datagram too short for a version.
    assert quic_version(bytes([0x43]) + bytes(20)) is None
    assert quic_version(bytes([0xC3, 0])) is None


def test_the_edge_is_named_as_a_connector_looks_for_it(network: Network) -> None:
    client = network["proxy"]
    found = client.probe(
        "resolve", CLOUDFLARE_EDGE_SERVICE, "--server", RESOLVER[0], "--type", "SRV"
    )
    assert found["rcode"] == 0
    assert sorted(cast("list[str]", found["answers"])) == [
        f"{name}:{CLOUDFLARE_EDGE_PORT}" for name, _ in CLOUDFLARE_EDGE
    ]
    for name, address in CLOUDFLARE_EDGE:
        assert client.probe("resolve", name, "--server", RESOLVER[0]) == {
            "rcode": 0,
            "answers": [address],
        }


def test_a_dial_is_recorded_with_its_peer(network: Network) -> None:
    root = network.layout.cloudflare_edge
    client = network["proxy"]
    port = str(CLOUDFLARE_EDGE_PORT)
    (_, first), (_, second) = CLOUDFLARE_EDGE
    cloudflare_edge.forget(root)
    try:
        # A datagram that is no QUIC, to one address; a TLS client,
        # which gets no answer, to the other.
        client.probe("send", first, "--port", port, "--payload", "ping")
        unanswered = client.probe(
            *("tls", second, "--port", port),
            *("--name", NAME, "--root", str(network.layout.pki.ca)),
        )
        assert unanswered["verified"] is False
        until(
            lambda: len(cloudflare_edge.contacts(root)) == 2,
            timeout=10,
            what="both dials recorded",
        )
        assert cloudflare_edge.contacts(root) == [
            Contact(peer=PROXY[0], edge=first, transport="udp"),
            Contact(peer=PROXY[0], edge=second, transport="tcp", server_name=NAME),
        ]
    finally:
        cloudflare_edge.forget(root)
