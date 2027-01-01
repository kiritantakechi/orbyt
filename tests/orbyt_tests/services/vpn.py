"""WireGuard and Tailscale VPN helpers against sandbox peers.

``WireGuard`` configures ``wg0`` on the router paired with a kernel
WireGuard interface in the ``wg-peer`` namespace. ``Tailnet`` joins both
the router and ``ts-peer`` to the emulated ``headscale`` control server,
advertising and approving the LAN subnet route and exit node.
"""

import json
import re
import shlex
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self, cast

from orbyt_tests.model import process
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.internet import HEADSCALE, WG_PEER
from orbyt_tests.sandbox.topology import LAN_PREFIX

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.net import Netns, Network
    from orbyt_tests.services.online import Online

WG_PORT = 51820
# Tunnel IPv4 addresses for the router and wg-peer.
WG_ADDRESSES = ("10.0.80.1", "10.0.80.2")
HEADSCALE_URL = f"https://{HEADSCALE[0]}"
TAILNET_USER = "orbyt"
EXIT_ROUTES = ("0.0.0.0/0", "::/0")
TAILSCALE_TIMEOUT = 180
HANDSHAKE_TIMEOUT = 60
# fw4 forward-chain jump installed once wg0's ifup firewall reload runs.
WG_FORWARDED = "nft list chain inet fw4 forward | grep -qF 'jump forward_wg '"

# The port the tests give tailscaled's Peer Relay, and an address that
# leads to it.
RELAY_PORT = 41642
RELAY_ENDPOINT = f"198.51.100.10:{RELAY_PORT}"
RELAY_TIMEOUT = 60
# Regex matching the rules that fw4 takes from the relays' services in
# procd: derper's instance, and the service that follows tailscaled,
# whose data is no instance's.
RELAY_RULE = re.compile(
    r"(tcp|udp) dport (\d+) .*"
    r'"!fw4: ubus:(?:derper\[derper\]|orbyt-peer-relay\[\*\]) rule'
)
# Regex matching top-level nftables table blocks.
TABLE = re.compile(r"^(table \S+ \S+) \{(.*?)^\}", re.MULTILINE | re.DOTALL)
# Mangle tables created by tailscaled's AddConnmarkSaveRule.
CONNMARK_TABLES = frozenset({"table ip mangle", "table ip6 mangle"})


def _wg(*args: str, key: str | None = None) -> str:
    return process.run("wg", *args, stdin=key).strip()


def key_pair() -> tuple[str, str]:
    """Generate a ``(private_key, public_key)`` WireGuard key pair."""
    private = _wg("genkey")
    return private, _wg("pubkey", key=private)


@dataclass(frozen=True, slots=True)
class WireGuard:
    """WireGuard tunnel between ``wg-peer`` and router ``wg0``."""

    peer: Netns

    @classmethod
    @contextmanager
    def connect(
        cls,
        online: Online,
        routes: Sequence[str],
        *,
        router_dials: bool = False,
        router_port: int = WG_PORT,
    ) -> Generator[Self]:
        """Key both peers and bring ``wg0`` up inside the block.

        Routes ``routes`` via ``wg-peer``'s ``wg0``. By default
        ``wg-peer`` initiates to the router; when ``router_dials`` is
        true, the router initiates from ``router_port``. Tears down
        ``wg-peer``'s interface on exit or setup failure.
        """
        router_private, router_public = key_pair()
        peer_private, peer_public = key_pair()
        dialed = (
            f"\nset network.wg_peer.endpoint_host='{WG_PEER[0]}'"
            f"\nset network.wg_peer.endpoint_port='{WG_PORT}'"
            "\nset network.wg_peer.persistent_keepalive='5'"
        )
        online.router.uci(
            f"set network.wg0.private_key='{router_private}'\n"
            f"set network.wg0.listen_port='{router_port}'\n"
            "set network.wg0.disabled='0'\n"
            "set network.wg_peer=wireguard_wg0\n"
            "set network.wg_peer.description='wg-peer'\n"
            f"set network.wg_peer.public_key='{peer_public}'\n"
            f"add_list network.wg_peer.allowed_ips='{WG_ADDRESSES[1]}/32'"
            + (dialed if router_dials else ""),
            "network",
        )
        online.router.run("/etc/init.d/network reload")
        peer = online.network["wg-peer"]
        key = online.network.layout.namespace("wg-peer") / "private.key"
        key.write_text(peer_private, encoding="utf-8")
        key.chmod(0o600)
        peer.run("ip", "link", "add", "wg0", "type", "wireguard")
        tunnel = cls(peer)
        try:
            listen: tuple[str, ...] = ("listen-port", str(WG_PORT))
            dial: tuple[str, ...] = (
                *("endpoint", f"{online.wan_address}:{router_port}"),
                *("persistent-keepalive", "5"),
            )
            if router_dials:
                dial = ()
            else:
                listen = ()
            peer.run(
                *("wg", "set", "wg0", *listen, "private-key", str(key)),
                *("peer", router_public, *dial, "allowed-ips", "0.0.0.0/0"),
            )
            peer.run("ip", "addr", "add", f"{WG_ADDRESSES[1]}/24", "dev", "wg0")
            peer.run("ip", "link", "set", "wg0", "up")
            for route in routes:
                peer.run("ip", "route", "add", route, "dev", "wg0")
            until(
                tunnel.has_handshaken,
                timeout=HANDSHAKE_TIMEOUT,
                what="a WireGuard handshake",
                notes=lambda: [
                    f"wg-peer:\n{peer.run('wg', 'show', 'wg0')}",
                    f"router:\n{online.router.run('wg show wg0; ifstatus wg0')}",
                ],
            )
            # Wait for fw4's asynchronous ifup reload to attach wg0 to
            # the wg zone forward chain after the handshake completes.
            until(
                lambda: online.router.returncode(WG_FORWARDED) == 0,
                timeout=HANDSHAKE_TIMEOUT,
                what="the firewall's rules for wg0",
                notes=lambda: [online.router.run("nft list chain inet fw4 forward")],
            )
            yield tunnel
        finally:
            peer.run("ip", "link", "del", "wg0")

    def router_endpoint(self) -> str:
        """Return the router ``address:port`` seen by ``wg-peer``."""
        (line,) = self.peer.run("wg", "show", "wg0", "endpoints").splitlines()
        return line.split()[1]

    def has_handshaken(self) -> bool:
        """Return whether ``wg-peer`` completed a handshake."""
        handshakes = self.peer.run("wg", "show", "wg0", "latest-handshakes").split()
        return len(handshakes) == 2 and handshakes[1] != "0"  # noqa: PLR2004 # one peer: key, time


def _headscale(network: Network, *args: str) -> Any:  # noqa: ANN401 # JSON
    config = network.layout.inet / "headscale.yaml"
    output = network["inet"].run(
        "headscale", f"--config={config}", *args, "--output=json"
    )
    return json.loads(output) if output.strip() else None


def _nodes(network: Network) -> list[JSONObject]:
    return cast("list[JSONObject]", _headscale(network, "nodes", "list") or [])


def _node(network: Network, name: str) -> int:
    (node,) = (
        node
        for node in _nodes(network)
        if name in (node.get("given_name"), node.get("name"))
    )
    return int(node["id"])


def _peer_tailscale(network: Network, *args: str, timeout: float = 60) -> str:
    socket = network.layout.namespace("ts-peer") / "tailscaled.sock"
    return network["ts-peer"].run(
        "tailscale", f"--socket={socket}", *args, timeout=timeout
    )


def clear(network: Network) -> None:
    """Withdraw approved routes and delete all nodes from ``headscale``.

    ``headscale`` releases advertised subnet routes only on route
    approval updates or node disconnect rather than node deletion, so
    routes are cleared explicitly before deleting each node.
    """
    for node in _nodes(network):
        identifier = f"--identifier={node['id']}"
        _headscale(network, "nodes", "approve-routes", identifier, "--routes=")
        _headscale(network, "nodes", "delete", identifier, "--force")


def _user(network: Network) -> JSONObject:
    """Return the ``headscale`` user, creating it on first use."""
    users = cast("list[JSONObject]", _headscale(network, "users", "list") or [])
    if not any(user["name"] == TAILNET_USER for user in users):
        _headscale(network, "users", "create", TAILNET_USER)
        users = cast("list[JSONObject]", _headscale(network, "users", "list"))
    (user,) = (user for user in users if user["name"] == TAILNET_USER)
    return user


def _approve(network: Network, prefixes: Sequence[str]) -> None:
    """Approve ``prefixes`` and exit-node routes on the router node."""
    _headscale(
        network,
        *("nodes", "approve-routes", f"--identifier={_node(network, 'router')}"),
        f"--routes={','.join((*prefixes, *EXIT_ROUTES))}",
    )


def preauth_key(network: Network) -> str:
    """Create and return a 1-hour reusable ``headscale`` preauth key."""
    created = _headscale(
        network,
        "preauthkeys",
        "create",
        f"--user={_user(network)['id']}",
        "--reusable",
        "--expiration=1h",
    )
    return str(created["key"])


def tailscale_tables(ruleset: str) -> dict[str, str]:
    """Return ``tailscaled`` nftables tables found in ``ruleset``."""
    return {
        name: rules
        for name, rules in TABLE.findall(ruleset)
        if name in CONNMARK_TABLES
        or re.search(r"^\tchain ts-", rules, flags=re.MULTILINE)
    }


def relay_ports(router: Router) -> set[tuple[str, int]]:
    """Return the protocols and ports open on the WAN for the relays."""
    rules = router.run("nft list chain inet fw4 input_wan")
    return {(protocol, int(port)) for protocol, port in RELAY_RULE.findall(rules)}


def wait_relay_ports(router: Router, *ports: tuple[str, int]) -> None:
    """Wait until the WAN opens ``ports`` alone for the relays."""
    until(
        lambda: relay_ports(router) == set(ports),
        timeout=RELAY_TIMEOUT,
        what=f"open ports {ports} on the WAN",
        notes=lambda: [
            router.run("nft list chain inet fw4 input_wan"),
            router.log("derper"),
            router.log("orbyt-peer-relay"),
        ],
    )


def wait_running(router: Router) -> None:
    """Wait until ``tailscaled`` on ``router`` reaches ``Running``."""

    def is_running() -> bool:
        status = router.run("tailscale status --json 2>/dev/null || true")
        state: object = json.loads(status).get("BackendState") if status else None
        return state == "Running"

    until(is_running, timeout=TAILSCALE_TIMEOUT, what="tailscaled in the tailnet")


def register(network: Network, url: str) -> None:
    """Approve an interactive ``headscale`` registration URL."""
    _headscale(
        network,
        *("auth", "register", f"--auth-id={url.rsplit('/', 1)[-1]}"),
        f"--user={_user(network)['name']}",
    )


@dataclass(frozen=True, slots=True)
class Tailnet:
    """Active ``headscale`` tailnet for ``router`` and ``ts-peer``."""

    network: Network
    router: Router
    router_address: str

    @property
    def peer(self) -> Netns:
        """Return the ``ts-peer`` namespace."""
        return self.network["ts-peer"]

    def peer_tailscale(self, *args: str, timeout: float = 60) -> str:
        """Invoke the ``tailscale`` CLI against ``ts-peer``'s daemon."""
        return _peer_tailscale(self.network, *args, timeout=timeout)

    @classmethod
    @contextmanager
    def join(cls, online: Online) -> Generator[Self]:
        """Join ``online.router`` and ``ts-peer`` to a clean tailnet.

        Clears stale ``headscale`` state before joining and logs
        ``ts-peer`` out while clearing ``headscale`` on exit or failure.
        """
        clear(online.network)
        try:
            yield cls._log_in(online)
        finally:
            _peer_tailscale(online.network, "logout")
            clear(online.network)

    @classmethod
    def _log_in(cls, online: Online) -> Self:
        key = preauth_key(online.network)
        login = (
            f"--login-server={HEADSCALE_URL}",
            f"--auth-key={key}",
            "--accept-dns=false",
        )
        # tailscaled loads the trusted CAs once: after the test CA came.
        online.router.run("/etc/init.d/tailscale restart")
        online.router.run(
            shlex.join(
                [
                    *("tailscale", "up", *login, "--hostname=router", "--timeout=60s"),
                    f"--advertise-routes={LAN_PREFIX}",
                    "--advertise-exit-node",
                ]
            ),
            timeout=TAILSCALE_TIMEOUT,
        )
        _approve(online.network, (LAN_PREFIX,))
        tailnet = cls(
            online.network, online.router, online.router.run("tailscale ip -4")
        )
        tailnet.peer_tailscale(
            *("up", *login, "--hostname=ts-peer", "--timeout=60s"),
            *("--accept-routes", "--netfilter-mode=off"),
            timeout=TAILSCALE_TIMEOUT,
        )
        until(
            lambda: (
                LAN_PREFIX in tailnet.peer.run("ip", "route", "show", "table", "52")
            ),
            timeout=TAILSCALE_TIMEOUT,
            what="the LAN route at ts-peer",
            notes=lambda: [
                tailnet.peer_tailscale("status"),
                json.dumps(_headscale(online.network, "nodes", "list-routes")),
            ],
        )
        # A route is not yet a path: the first packets wait for the
        # tunnel.
        until(
            tailnet.is_reachable,
            timeout=TAILSCALE_TIMEOUT,
            what="the router over the tailnet",
        )
        return tailnet

    def is_reachable(self) -> bool:
        """Return whether the router answers.

        The probe is ts-peer's tailscale ping.
        """
        try:
            self.peer_tailscale("ping", "--c=1", "--timeout=5s", self.router_address)
        except subprocess.CalledProcessError:
            return False
        return True

    @contextmanager
    def serving(self, prefix: str) -> Generator[None]:
        """Have the router serve ``prefix`` too, for the context.

        The router advertises it, headscale approves it, and the context
        starts once ts-peer routes it; the router serves the LAN alone
        again at its end, a failure on the way included.
        """
        self._advertise((LAN_PREFIX, prefix))
        try:
            until(
                lambda: prefix in self.peer.run("ip", "route", "show", "table", "52"),
                timeout=TAILSCALE_TIMEOUT,
                what=f"the route to {prefix} at ts-peer",
                notes=lambda: [
                    self.peer_tailscale("status"),
                    json.dumps(_headscale(self.network, "nodes", "list-routes")),
                ],
            )
            yield
        finally:
            self._advertise((LAN_PREFIX,))

    def _advertise(self, prefixes: Sequence[str]) -> None:
        # tailscale set keeps the exit node offered.
        self.router.run(
            shlex.join(["tailscale", "set", f"--advertise-routes={','.join(prefixes)}"])
        )
        _approve(self.network, prefixes)

    def use_exit_node(self, *, on: bool) -> None:
        """Have ts-peer send its internet traffic through the router.

        With ``on`` false, it stops.
        """
        self.peer_tailscale("set", f"--exit-node={self.router_address if on else ''}")
