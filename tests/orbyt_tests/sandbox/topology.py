"""The sandbox's topology, as data.

Bridges, with the emulator's taps and the test runner's address, and
network namespaces, whose ports are veth pairs to the bridges, each port
with static addresses or a DHCP client, plus routes and daemons.
``topology`` makes it for a board: a segment per port of the board
(board-model D7), and the ISP and internet of ``UPSTREAM``.

```
client-a ─┐                                                      ┌ inet
client-b ─┼─ br-lan ─ LAN │ router │ WAN ─ br-wan ─ isp ─ br-inet┤
runner   ─┘ 10.0.0.0/24   │ (QEMU) │  PPPoE        (BRAS)        └ proxy
client-c ── br-lan2 ─ LAN │        │   (a second LAN port)
```

``inet`` runs netprobe, dns and iperf3; ``proxy`` is the socks5 exit,
and ``landing`` one beside it that takes its connections alone.
"""

import itertools
import string
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.sandbox import internet, isp, netprobe

if TYPE_CHECKING:
    from orbyt_tests.model.boards import Board

# The LAN, the router's address on it (its default, which the harness
# logs in to) and the runner's.
LAN_PREFIX = "10.0.0.0/24"
ROUTER_ADDRESS = "10.0.0.1"
RUNNER_ADDRESS = "10.0.0.2"
# The router's PPPoE session with the ISP.
WAN_DEVICE = "pppoe-wan"
# The emulated internet: probe targets the tests route differently
# (direct or through the proxy), the ISP's resolver, the socks5 exit,
# and the one behind it, which refuses everyone else.
INET_GATEWAY = ("203.0.113.1", "2001:db8:ffff::1")
DIRECT_TARGET = ("203.0.113.10", "2001:db8:ffff::10")
# The name the internet's DNS gives DIRECT_TARGET.
DIRECT_NAME = "direct.example.net"
PROXIED_TARGET = ("203.0.113.20", "2001:db8:ffff::20")
PROXY_GATEWAY = ("198.51.100.1", "2001:db8:53::1")
PROXY = ("198.51.100.53", "2001:db8:53::53")
LANDING = "198.51.100.54"
PROXY_PORT = 1080
# The ports of the internet's DNS and HTTPS servers.
DNS_PORT = 53
HTTPS_PORT = 443
IPERF_PORTS = (5201, 5202)


@dataclass(frozen=True, slots=True)
class Bridge:
    """A bridge in the sandbox.

    ``tap`` is the emulator's port on it, if any.
    """

    name: str
    tap: str | None = None
    address: str | None = None


@dataclass(frozen=True, slots=True)
class Port:
    """A namespace's veth to a bridge.

    The port has static ``addresses``, a DHCP client, or neither.
    """

    bridge: str
    addresses: tuple[str, ...] = ()
    dhcp: bool = False


@dataclass(frozen=True, slots=True)
class Daemon:
    """A daemon of a namespace, and how it shows that it is ready.

    ``listening`` are the ``ss`` arguments that list the socket it
    serves on, ``makes`` a file it makes. In either, and in the
    command, ``{workdir}`` is replaced with the namespace's directory,
    and ``{pki}`` with the sandbox's test CA (a ``PKI``). With neither,
    the tests wait for its service themselves (the ISP's sessions), and
    the sandbox sees only that it does not exit at once (test-hygiene
    D3).
    """

    command: tuple[str, ...]
    listening: tuple[str, ...] = ()
    makes: str | None = None


def _socket(port: int, address: str | None) -> str:
    """Return the ``ss`` filter of a socket on a port and address."""
    return f"sport = :{port}" if address is None else f"src {address}:{port}"


def _tcp(port: int, address: str | None = None) -> tuple[str, ...]:
    """Return the ``ss`` arguments of a listening TCP socket."""
    return ("-Hltn", _socket(port, address))


def _udp(port: int, address: str | None = None) -> tuple[str, ...]:
    """Return the ``ss`` arguments of a bound UDP socket."""
    return ("-Hlun", _socket(port, address))


@dataclass(frozen=True, slots=True)
class Namespace:
    """A network namespace; its ports are eth0, eth1, ... in order.

    ``sysctls`` are ``key=value`` settings of the namespace, ``routes``
    are ``ip route add`` arguments, ``daemons`` what runs inside it.
    """

    name: str
    ports: tuple[Port, ...]
    sysctls: tuple[str, ...] = ()
    routes: tuple[str, ...] = ()
    daemons: tuple[Daemon, ...] = ()


@dataclass(frozen=True, slots=True)
class Topology:
    """Everything the sandbox contains."""

    bridges: tuple[Bridge, ...]
    namespaces: tuple[Namespace, ...]


# The ISP and the internet behind the router's WAN port, the same for
# every board.
UPSTREAM = (
    Namespace(
        "isp",
        ports=(
            Port("br-wan"),
            Port(
                "br-inet",
                addresses=tuple(
                    f"{gateway}/{length}"
                    for gateways in (INET_GATEWAY, PROXY_GATEWAY)
                    for gateway, length in zip(gateways, (24, 64), strict=True)
                ),
            ),
        ),
        sysctls=(
            "net.ipv4.ip_forward=1",
            "net.ipv6.conf.all.forwarding=1",
            # A session's link-local address is its own: kea binds to it
            # as soon as IPv6CP is up, before duplicate detection would
            # end.
            "net.ipv6.conf.default.accept_dad=0",
        ),
        daemons=(
            Daemon(
                (
                    "pppoe-server",
                    "-F",
                    "-I",
                    "eth0",
                    "-L",
                    isp.BRAS_ADDRESS,
                    "-R",
                    isp.POOL_START,
                    "-N",
                    str(isp.POOL_SIZE),
                    "-O",
                    "/etc/ppp/pppoe-server-options",
                ),
            ),
        ),
    ),
    Namespace(
        "inet",
        ports=(
            Port(
                "br-inet",
                addresses=(
                    *(
                        f"{address}/{length}"
                        for addresses in (isp.RESOLVER, DIRECT_TARGET, PROXIED_TARGET)
                        for address, length in zip(addresses, (24, 64), strict=True)
                    ),
                    *(f"{address}/24" for _, address in internet.SERVERS),
                    f"{internet.CLOUDFLARE_NS}/24",
                    *(f"{address}/24" for _, address in internet.CLOUDFLARE_EDGE),
                ),
            ),
        ),
        routes=tuple(f"default via {gateway}" for gateway in INET_GATEWAY),
        daemons=(
            Daemon(
                (
                    sys.executable,
                    "-m",
                    "orbyt_tests.sandbox.netprobe",
                    "serve",
                    "--port",
                    str(netprobe.PORT),
                ),
                listening=_tcp(netprobe.PORT),
            ),
            Daemon(
                (
                    "dnsmasq",
                    "--keep-in-foreground",
                    "--conf-file=/dev/null",
                    # Empty user and group: keep the sandbox's identity;
                    # setgroups is not allowed in a user namespace.
                    "--user=",
                    "--group=",
                    "--log-facility=-",
                    "--log-queries",
                    "--pid-file=",
                    "--bind-interfaces",
                    *(f"--listen-address={address}" for address in isp.RESOLVER),
                    "--no-resolv",
                    "--no-hosts",
                    # The one zone the internet serves, anything else
                    # is NXDOMAIN (host records win over address
                    # rules). Every name under any.example.net
                    # resolves, in both families, so each test query
                    # can be one no cache has seen. Not a .test zone:
                    # the router's dnsmasq keeps RFC 6761 names local
                    # and never forwards them.
                    "--address=/#/",
                    *(f"--address=/any.example.net/{to}" for to in DIRECT_TARGET),
                    f"--host-record={DIRECT_NAME},{DIRECT_TARGET[0]},{DIRECT_TARGET[1]}",
                    "--host-record=proxied.example.net,{},{}".format(*PROXIED_TARGET),
                    *(
                        f"--host-record={name},{address}"
                        for name, address in internet.SERVERS
                    ),
                    # The Cloudflare stand-in's zone is its name
                    # server's to answer.
                    f"--server=/{internet.CLOUDFLARE_ZONE}/{internet.CLOUDFLARE_NS}",
                    # Cloudflare's edge, as a tunnel's connector looks
                    # for it.
                    *(
                        f"--srv-host={internet.CLOUDFLARE_EDGE_SERVICE},{name},"
                        f"{internet.CLOUDFLARE_EDGE_PORT}"
                        for name, _ in internet.CLOUDFLARE_EDGE
                    ),
                    *(
                        f"--host-record={name},{address}"
                        for name, address in internet.CLOUDFLARE_EDGE
                    ),
                ),
                listening=_udp(DNS_PORT, isp.RESOLVER[0]),
            ),
            *(
                Daemon(
                    ("iperf3", "--server", "--port", str(port)), listening=_tcp(port)
                )
                for port in IPERF_PORTS
            ),
            Daemon(
                ("registry", "serve", "{workdir}/registry.yml"),
                listening=_tcp(HTTPS_PORT, internet.REGISTRY[1]),
            ),
            Daemon(
                ("headscale", "serve", "--config", "{workdir}/headscale.yaml"),
                listening=_tcp(HTTPS_PORT, internet.HEADSCALE[1]),
            ),
            Daemon(
                (
                    *(
                        sys.executable,
                        "-m",
                        "orbyt_tests.sandbox.releases_api",
                        "{workdir}/releases",
                    ),
                    *(
                        "--address",
                        internet.RELEASES[1],
                        "--name",
                        internet.RELEASES[0],
                    ),
                    "--certificate={pki.certificate}",
                    "--key={pki.key}",
                ),
                listening=_tcp(HTTPS_PORT, internet.RELEASES[1]),
            ),
            Daemon(
                (
                    *(
                        sys.executable,
                        "-m",
                        "orbyt_tests.sandbox.cloudflare_api",
                        "{workdir}/cloudflare",
                    ),
                    *("--address", internet.CLOUDFLARE[1]),
                    "--certificate={pki.certificate}",
                    "--key={pki.key}",
                ),
                listening=_tcp(HTTPS_PORT, internet.CLOUDFLARE[1]),
            ),
            Daemon(
                (
                    *(
                        sys.executable,
                        "-m",
                        "orbyt_tests.sandbox.cloudflare_dns",
                        "{workdir}/cloudflare",
                    ),
                    *("--address", internet.CLOUDFLARE_NS),
                ),
                listening=_udp(DNS_PORT, internet.CLOUDFLARE_NS),
            ),
            Daemon(
                (
                    *(
                        sys.executable,
                        "-m",
                        "orbyt_tests.sandbox.cloudflare_edge",
                        "{workdir}/cloudflare-edge",
                    ),
                    *(
                        argument
                        for _, address in internet.CLOUDFLARE_EDGE
                        for argument in ("--address", address)
                    ),
                    *("--port", str(internet.CLOUDFLARE_EDGE_PORT)),
                ),
                # The last socket it binds.
                listening=_tcp(
                    internet.CLOUDFLARE_EDGE_PORT, internet.CLOUDFLARE_EDGE[-1][1]
                ),
            ),
            Daemon(
                (
                    # Every order validated anew, at once, and no
                    # nonce refused for the client to retry.
                    *("env", "PEBBLE_VA_NOSLEEP=1", "PEBBLE_WFE_NONCEREJECT=0"),
                    "PEBBLE_AUTHZREUSE=0",
                    *("pebble", "-config", "{workdir}/pebble.json"),
                    *("-dnsserver", f"{isp.RESOLVER[0]}:{DNS_PORT}"),
                ),
                listening=_tcp(HTTPS_PORT, internet.ACME[1]),
            ),
        ),
    ),
    Namespace(
        "proxy",
        ports=(
            Port(
                "br-inet",
                addresses=tuple(
                    f"{address}/{length}"
                    for address, length in zip(PROXY, (24, 64), strict=True)
                ),
            ),
        ),
        routes=tuple(f"default via {gateway}" for gateway in PROXY_GATEWAY),
        daemons=(
            Daemon(
                ("microsocks", "-i", "::", "-p", str(PROXY_PORT)),
                listening=_tcp(PROXY_PORT),
            ),
        ),
    ),
    Namespace(
        "landing",
        ports=(Port("br-inet", addresses=(f"{LANDING}/24",)),),
        routes=(f"default via {PROXY_GATEWAY[0]}",),
        daemons=(
            Daemon(
                (
                    *("microsocks", "-i", LANDING, "-p", str(PROXY_PORT)),
                    # The one address that needs no password, which
                    # nobody is given.
                    *("-w", PROXY[0], "-u", "nobody", "-P", "nobody"),
                ),
                listening=_tcp(PROXY_PORT, LANDING),
            ),
        ),
    ),
    # A remote WireGuard device; the tests make its tunnel, a wireguard
    # link of the host kernel, with the keys they push to the router.
    Namespace(
        "wg-peer",
        ports=(
            Port(
                "br-inet",
                addresses=tuple(
                    f"{address}/{length}"
                    for address, length in zip(internet.WG_PEER, (24, 64), strict=True)
                ),
            ),
        ),
        routes=tuple(f"default via {gateway}" for gateway in INET_GATEWAY),
    ),
    # A tailnet device: tailscaled on a TUN of its own, trusting the
    # test CA.
    Namespace(
        "ts-peer",
        ports=(
            Port(
                "br-inet",
                addresses=tuple(
                    f"{address}/{length}"
                    for address, length in zip(internet.TS_PEER, (24, 64), strict=True)
                ),
            ),
        ),
        routes=tuple(f"default via {gateway}" for gateway in INET_GATEWAY),
        daemons=(
            Daemon(
                (
                    "env",
                    "SSL_CERT_FILE={pki.ca}",
                    "tailscaled",
                    "--no-logs-no-support",
                    "--statedir={workdir}",
                    "--socket={workdir}/tailscaled.sock",
                    "--tun=tailscale0",
                    "--port=41641",
                ),
                makes="{workdir}/tailscaled.sock",
            ),
        ),
    ),
)


def segments(board: Board) -> tuple[str, ...]:
    """Return the segment each of the board's ports joins.

    The segments follow the board's order (board-model D7).

    The WAN port's segment is ``wan``, the LAN ports' are ``lan``,
    ``lan2``, ...
    """
    lans = itertools.chain(("lan",), (f"lan{number}" for number in itertools.count(2)))
    return tuple("wan" if port.role == "wan" else next(lans) for port in board.ports)


def taps(board: Board) -> tuple[str, ...]:
    """Return the emulator's tap of each of the board's ports."""
    return tuple(f"emu-{segment}" for segment in segments(board))


def topology(board: Board) -> Topology:
    """Return the sandbox around the emulated board.

    It has a segment per port, the LAN clients and the upstream.

    The runner, ``client-a`` and ``client-b`` share the first LAN port's
    segment; every further LAN port's segment has a client of its own,
    ``client-c`` on.
    """
    lans = [segment for segment in segments(board) if segment != "wan"]
    clients = zip(string.ascii_lowercase, (lans[0], *lans), strict=False)
    return Topology(
        bridges=(
            *(
                Bridge(
                    f"br-{segment}",
                    tap=tap,
                    address=f"{RUNNER_ADDRESS}/24" if segment == lans[0] else None,
                )
                for segment, tap in zip(segments(board), taps(board), strict=True)
            ),
            Bridge("br-inet"),
        ),
        namespaces=(
            *(
                Namespace(f"client-{letter}", ports=(Port(f"br-{segment}", dhcp=True),))
                for letter, segment in clients
            ),
            *UPSTREAM,
        ),
    )
