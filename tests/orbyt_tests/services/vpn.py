"""The router's VPNs and their peers (r4s-services D6, D10).

The peers are on the emulated internet.

The image presets no keys: the tests write them the way the config push
does. ``WireGuard`` gives the router's wg0 its key and wg-peer as its
one peer, whose end is a wireguard link of the host kernel in wg-peer's
namespace. ``Tailnet`` logs the router and ts-peer into headscale with a
preauth key; the router advertises the LAN and itself as an exit node,
and headscale approves both, as an administrator would. Another of the
router's networks reaches the tailnet only as a subnet route of its own
(``Tailnet.serving``): tailscaled keeps the networks of the exit node's
own interfaces out of the default routes, as a guest network would.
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
# The router's and wg-peer's addresses in the tunnel.
WG_ADDRESSES = ("10.0.80.1", "10.0.80.2")
HEADSCALE_URL = f"https://{HEADSCALE[0]}"
TAILNET_USER = "orbyt"
EXIT_ROUTES = ("0.0.0.0/0", "::/0")
TAILSCALE_TIMEOUT = 180
HANDSHAKE_TIMEOUT = 60
# What succeeds once the firewall forwards what comes through wg0: fw4
# jumps to the wg zone's chain only from a device the zone has, and wg0
# is the zone's only once the reload for its ifup has run.
WG_FORWARDED = "nft list chain inet fw4 forward | grep -qF 'jump forward_wg '"

# A table in nft's listing of a ruleset: its name with its family, and
# its rules.
TABLE = re.compile(r"^(table \S+ \S+) \{(.*?)^\}", re.MULTILINE | re.DOTALL)
# The tables whose rules carry tailscaled's marks over to a connection's
# replies (its AddConnmarkSaveRule). Nothing else on the router has a
# table of these names, and no chain in them has one of tailscaled's.
CONNMARK_TABLES = frozenset({"table ip mangle", "table ip6 mangle"})


def _wg(*args: str, key: str | None = None) -> str:
    return process.run("wg", *args, stdin=key).strip()


def key_pair() -> tuple[str, str]:
    """Return a new WireGuard private key and its public key."""
    private = _wg("genkey")
    return private, _wg("pubkey", key=private)


@dataclass(frozen=True, slots=True)
class WireGuard:
    """wg-peer connected to the router's wg0."""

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
        """Key both ends and bring the tunnel up for the context.

        wg-peer routes ``routes`` through it. wg-peer dials the router,
        as a remote device does; with ``router_dials`` the router dials
        wg-peer, as one end of a link between sites does, from its
        listen port, ``router_port``, and wg-peer learns where the
        router is from the handshake.

        The context starts once the router's firewall forwards what
        comes through the tunnel.

        The context's end takes wg-peer's tunnel down again, as does a
        failure on the way, so that the session's namespace holds none
        for the next one (test-hygiene D3). The router's end goes back
        with its snapshot.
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
            # The dialed end listens where the other dials it; the
            # dialing end keeps the tunnel alive.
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
            # Past the limit, both ends as they stand, their private
            # keys hidden by wg.
            until(
                tunnel.has_handshaken,
                timeout=HANDSHAKE_TIMEOUT,
                what="a WireGuard handshake",
                notes=lambda: [
                    f"wg-peer:\n{peer.run('wg', 'show', 'wg0')}",
                    f"router:\n{online.router.run('wg show wg0; ifstatus wg0')}",
                ],
            )
            # The handshake can come before the firewall's reload for
            # wg0's ifup, which forwards nothing from the tunnel until
            # it has run (run 48680771492, R4S services).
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
        """Return the router's address:port as wg-peer last saw it."""
        (line,) = self.peer.run("wg", "show", "wg0", "endpoints").splitlines()
        return line.split()[1]

    def has_handshaken(self) -> bool:
        """Return whether wg-peer has handshaken with the router."""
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
    """Remove every node from headscale, routes withdrawn first.

    The tailnet starts empty.

    headscale (0.27) lets go of the routes a node serves when their
    approval changes or the node goes offline, not when it is deleted: a
    router deleted while it serves the LAN route would keep the next one
    from ever serving it.
    """
    for node in _nodes(network):
        identifier = f"--identifier={node['id']}"
        _headscale(network, "nodes", "approve-routes", identifier, "--routes=")
        _headscale(network, "nodes", "delete", identifier, "--force")


def _user(network: Network) -> JSONObject:
    """Return the tailnet's user, made first if headscale has none."""
    users = cast("list[JSONObject]", _headscale(network, "users", "list") or [])
    if not any(user["name"] == TAILNET_USER for user in users):
        _headscale(network, "users", "create", TAILNET_USER)
        users = cast("list[JSONObject]", _headscale(network, "users", "list"))
    (user,) = (user for user in users if user["name"] == TAILNET_USER)
    return user


def _approve(network: Network, prefixes: Sequence[str]) -> None:
    """Approve the router's routes: ``prefixes`` and its exit node.

    The approval replaces the one before: a route left out is withdrawn.
    """
    _headscale(
        network,
        *("nodes", "approve-routes", f"--identifier={_node(network, 'router')}"),
        f"--routes={','.join((*prefixes, *EXIT_ROUTES))}",
    )


def preauth_key(network: Network) -> str:
    """Return a new reusable preauth key of the tailnet's user.

    The key is valid for an hour.
    """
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
    """Return tailscaled's tables of an nftables ruleset, by name.

    They are the ones that hold its chains, named ts-*, and the ones of
    its connection marks, which stay once it has left the tailnet, their
    chains empty.
    """
    return {
        name: rules
        for name, rules in TABLE.findall(ruleset)
        if name in CONNMARK_TABLES
        or re.search(r"^\tchain ts-", rules, flags=re.MULTILINE)
    }


def wait_running(router: Router) -> None:
    """Wait until the router's tailscaled is logged in to a tailnet."""

    def is_running() -> bool:
        status = router.run("tailscale status --json 2>/dev/null || true")
        state: object = json.loads(status).get("BackendState") if status else None
        return state == "Running"

    until(is_running, timeout=TAILSCALE_TIMEOUT, what="tailscaled in the tailnet")


def register(network: Network, url: str) -> None:
    """Register the node that waits on a login link, as the tailnet's.

    This is what an administrator who opens the link does; headscale's
    link ends in the registration's ID.
    """
    _headscale(
        network,
        *("auth", "register", f"--auth-id={url.rsplit('/', 1)[-1]}"),
        f"--user={_user(network)['name']}",
    )


@dataclass(frozen=True, slots=True)
class Tailnet:
    """The router and ts-peer logged into headscale."""

    network: Network
    router: Router
    router_address: str

    @property
    def peer(self) -> Netns:
        """ts-peer's namespace."""
        return self.network["ts-peer"]

    def peer_tailscale(self, *args: str, timeout: float = 60) -> str:
        """Run the tailscale CLI against ts-peer's tailscaled."""
        return _peer_tailscale(self.network, *args, timeout=timeout)

    @classmethod
    @contextmanager
    def join(cls, online: Online) -> Generator[Self]:
        """Log the router and ts-peer into the tailnet for the context.

        The router is a subnet router and exit node.

        The tailnet starts empty: a node an earlier module left behind
        goes first. The context's end logs ts-peer out and empties the
        tailnet again, as does a failure on the way (test-hygiene D3).
        The router's login goes back with its snapshot.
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
