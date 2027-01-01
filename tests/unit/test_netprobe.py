"""Unit tests of orbyt_tests.sandbox.netprobe.

They run every mode between two plain network namespaces.

``solicit-prefix`` needs a DHCPv6 server on a PPP link,
``solicit-router`` a router and ``stun`` a DERP server; test_isp and the
system tests cover them.
"""

import json
import subprocess
import sys
import time
from typing import TYPE_CHECKING, NamedTuple, cast

import pytest

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import pki
from orbyt_tests.sandbox.net import Netns, ip
from orbyt_tests.sandbox.netprobe import BULK_PORT, PORT, TIMEOUT, Seen
from orbyt_tests.sandbox.netprobe.server import BIG
from orbyt_tests.sandbox.netprobe.wire import BULK_BLOCK

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

# Requires network namespaces plus the sandbox's dnsmasq and openssl.
pytestmark = pytest.mark.test_environment

# How long the servers of a test may take to listen.
LISTEN_TIMEOUT = 10
SERVER = ("192.0.2.200", "2001:db8:1::200")
CLIENT = ("192.0.2.100", "2001:db8:1::100")
# A second address of the server: answers must come from the address
# asked.
SECOND = ("192.0.2.201", "2001:db8:1::201")
# A TLS server that reads one request and ends before it answers, as
# uhttpd can when procd restarts it on a new certificate.
HANG_UP = """
import socket, ssl, sys
certificate, key, address, port = sys.argv[1:]
context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
context.load_cert_chain(certificate, key)
with socket.create_server((address, int(port))) as listener:
    connection, _ = listener.accept()
    with context.wrap_socket(connection, server_side=True) as secured:
        secured.recv(1024)
"""
HANG_UP_PORT = 40002
# A second of new flows, 50 of them.
FLOW_RATE = 50


class Pair(NamedTuple):
    """Two namespaces joined by a veth.

    The server runs netprobe and dnsmasq.
    """

    client: Netns
    server: Netns


@pytest.fixture(scope="module")
def pair(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Pair]:
    """Build the pair and start the server's daemons."""
    workdir: Path = tmp_path_factory.mktemp("netprobe")
    with Netns("probe-server") as server, Netns("probe-client") as client:
        ip(
            *("link", "add", "eth0", "netns", str(server.pid), "type", "veth"),
            *("peer", "name", "eth0", "netns", str(client.pid)),
        )
        for netns, addresses in ((server, SERVER), (client, CLIENT)):
            netns.run("ip", "link", "set", "lo", "up")
            netns.run("ip", "link", "set", "eth0", "up")
            netns.run("ip", "addr", "add", f"{addresses[0]}/24", "dev", "eth0")
            netns.run("ip", "addr", "add", f"{addresses[1]}/64", "dev", "eth0", "nodad")
        for address, length in zip(SECOND, (24, 64), strict=True):
            server.run(
                "ip", "addr", "add", f"{address}/{length}", "dev", "eth0", "nodad"
            )
        daemons = [
            server.spawn(sys.executable, "-m", "orbyt_tests.sandbox.netprobe", "serve"),
            server.spawn(
                "dnsmasq",
                "--keep-in-foreground",
                "--conf-file=/dev/null",
                "--user=",
                "--group=",
                "--pid-file=",
                f"--log-facility={workdir / 'dnsmasq.log'}",
                "--no-resolv",
                "--no-hosts",
                "--bind-interfaces",
                f"--listen-address={SERVER[0]}",
                "--host-record=probe.example.net,{},{}".format(*SERVER),
            ),
        ]
        try:
            until(
                lambda: server.run("ss", "-Hln", f"sport = :{PORT}"),
                timeout=LISTEN_TIMEOUT,
                what="the servers listening",
                every=0.1,
            )
            yield Pair(client, server)
        finally:
            for daemon in daemons:
                daemon.terminate()
                daemon.wait()


@pytest.fixture
def client(pair: Pair) -> Netns:
    return pair.client


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_tcp_reports_the_peer_and_mss(client: Netns, family: int) -> None:
    before = time.time_ns()
    seen = client.probe("tcp", SERVER[family])
    assert seen["address"] == CLIENT[family]
    # The SYN's MSS on the pair's link of 1500 bytes: less IPv4's or
    # IPv6's header and TCP's.
    assert seen["mss"] == (1460, 1440)[family]
    # The answer was made while the probe ran, by the tests' clock.
    assert before <= cast("int", seen["answered"]) <= time.time_ns()


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_mptcp_reports_the_peer_and_its_time(client: Netns, family: int) -> None:
    seen = client.probe("mptcp", SERVER[family])
    assert seen["address"] == CLIENT[family]
    assert 0 < cast("float", seen["seconds"]) < TIMEOUT
    assert seen["tcpi_total_retrans"] == 0


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_download_brings_the_bytes_asked_for(client: Netns, family: int) -> None:
    # Some blocks and a part of one, from the client's address.
    size = 3 * BULK_BLOCK + 1
    seen = client.probe(
        "download", SERVER[family], "--bytes", str(size), "--bind", CLIENT[family]
    )
    assert seen == {"bytes": size}
    # A connection that asks for nothing holds up no one: the next
    # download is whole.
    assert client.probe("connect", SERVER[family], "--port", str(BULK_PORT)) == {
        "connection": "accepted"
    }
    assert client.probe("download", SERVER[family], "--bytes", "1") == {"bytes": 1}


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_connect_tells_accepted_from_refused(client: Netns, family: int) -> None:
    assert client.probe("connect", SERVER[family], "--port", str(PORT)) == {
        "connection": "accepted"
    }
    assert client.probe("connect", SERVER[family], "--port", "9") == {
        "connection": "refused"
    }


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_greeting_returns_what_the_server_says_first(
    client: Netns, family: int
) -> None:
    # netprobe's TCP server speaks first: it sends what it saw of the
    # client.
    seen = client.probe("greeting", SERVER[family], "--port", str(PORT))
    assert json.loads(cast("str", seen["greeting"]))["address"] == CLIENT[family]


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_udp_reports_the_peer(client: Netns, family: int) -> None:
    seen = client.probe("udp", SERVER[family], "--source-port", "40000")
    assert (seen["address"], seen["port"]) == (CLIENT[family], 40000)


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_answers_come_from_the_address_asked(client: Netns, family: int) -> None:
    assert client.probe("udp", SECOND[family])["from"] == SECOND[family]
    assert client.probe("esp", SECOND[family]) == {"address": CLIENT[family]}


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_http_reports_the_peer(client: Netns, family: int) -> None:
    host = f"[{SERVER[1]}]" if family else SERVER[0]
    fetch = f"import urllib.request as u; print(u.urlopen('http://{host}/').read().decode())"
    seen = json.loads(client.run(sys.executable, "-c", fetch))
    assert seen["address"] == CLIENT[family]


@pytest.mark.parametrize("sources", [(), ("--sources", "4")], ids=["fresh", "pooled"])
def test_flows_start_at_their_rate(client: Netns, sources: tuple[str, ...]) -> None:
    # Every flow, the last (rate - 1) / rate s after the first: never
    # earlier, whatever the load.
    start = time.monotonic()
    rate = str(FLOW_RATE)
    sent = client.probe("flows", SERVER[0], "--rate", rate, "--seconds", "1", *sources)[
        "sent"
    ]
    assert sent == FLOW_RATE
    assert time.monotonic() - start >= (FLOW_RATE - 1) / FLOW_RATE


def test_big_reply_arrives_whole(client: Netns) -> None:
    assert client.probe("udp", SERVER[0], "--big")["size"] == BIG


@pytest.mark.parametrize("family", [0, 1], ids=["ipv4", "ipv6"])
def test_esp_is_answered_with_the_source(client: Netns, family: int) -> None:
    assert client.probe("esp", SERVER[family], "--spi", "0x1234") == {
        "address": CLIENT[family]
    }


def _heard(pair: Pair, probe: str, *options: str) -> tuple[Seen, Seen]:
    """Have the server send the client a datagram with ``probe``.

    Return what the client heard and what the probe returned.
    """
    command = (
        sys.executable,
        "-m",
        "orbyt_tests.sandbox.netprobe",
        "listen",
        "--port",
        "40001",
    )
    with subprocess.Popen(
        pair.client.argv(*command), stdout=subprocess.PIPE
    ) as listener:
        until(
            lambda: pair.client.run("ss", "-Hlun", "sport = :40001"),
            timeout=LISTEN_TIMEOUT,
            what="the listener",
            every=0.1,
        )
        sent = pair.server.probe(probe, CLIENT[0], "--port", "40001", *options)
        seen = cast("Seen", json.loads(listener.communicate(timeout=10)[0]))
    return seen, sent


def test_listen_receives_what_send_sends(pair: Pair) -> None:
    seen, sent = _heard(pair, "send", "--payload", "ping")
    assert seen == {"address": SERVER[0], "port": sent["port"], "payload": "ping"}


def test_flows_have_the_source_and_size_asked(pair: Pair) -> None:
    once = ("--rate", "1", "--seconds", "1")
    seen, _ = _heard(pair, "flows", *once, "--bind", SECOND[0], "--size", "100")
    assert seen["address"] == SECOND[0]
    assert len(str(seen["payload"])) == 100


@pytest.mark.parametrize(("kind", "family"), [("A", 0), ("AAAA", 1)])
def test_resolve_returns_the_records(client: Netns, kind: str, family: int) -> None:
    seen = client.probe(
        "resolve", "probe.example.net", "--server", SERVER[0], "--type", kind
    )
    assert seen == {"rcode": 0, "answers": [SERVER[family]]}


def test_resolve_over_tcp_returns_the_records(client: Netns) -> None:
    seen = client.probe("resolve", "probe.example.net", "--server", SERVER[0], "--tcp")
    assert seen == {"rcode": 0, "answers": [SERVER[0]]}


def test_resolve_reports_an_unknown_name(client: Netns) -> None:
    seen = client.probe("resolve", "missing.example.net", "--server", SERVER[0])
    assert seen["answers"] == []


def test_tls_takes_a_server_that_hangs_up_for_no_answer(
    pair: Pair, tmp_path: Path
) -> None:
    authority = pki.issue(tmp_path / "pki", ["probe.example.net"], [])
    server = pair.server.spawn(
        *(sys.executable, "-c", HANG_UP),
        *(str(authority.certificate), str(authority.key)),
        *(SERVER[0], str(HANG_UP_PORT)),
    )
    try:
        until(
            lambda: pair.server.run("ss", "-Hlnt", f"sport = :{HANG_UP_PORT}"),
            timeout=LISTEN_TIMEOUT,
            what="the server",
            every=0.1,
        )
        seen = pair.client.probe(
            *("tls", SERVER[0], "--port", str(HANG_UP_PORT)),
            *("--name", "probe.example.net", "--root", str(authority.ca)),
        )
    finally:
        server.kill()
        server.wait()
    assert seen == {"verified": False, "reason": "closed without an answer"}
