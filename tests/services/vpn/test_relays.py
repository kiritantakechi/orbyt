"""services/vpn: the relays the router offers to its tailnet.

The DERP server and tailscaled's Peer Relay, set up through the
operations of Tailscale's page and seen from the internet: what fw4
opens on the WAN for them, whom the DERP server's certificate comes
from, and what the page gives an administrator for the tailnet's control
server. The proxy is on, as on a router in use.
"""

import hashlib
import json
import shlex
import ssl
from contextlib import contextmanager
from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest
import yaml

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_TAILSCALE, page_answer
from orbyt_tests.device.privileges import daemon, privileges, user_id
from orbyt_tests.model.poll import until
from orbyt_tests.services.vpn import (
    RELAY_ENDPOINT,
    RELAY_PORT,
    TAILSCALE_TIMEOUT,
    relay_ports,
    wait_relay_ports,
)

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.netprobe import Seen
    from orbyt_tests.services.online import Online
    from orbyt_tests.services.vpn import Tailnet

# What the router ships is read before the first change.
pytestmark = pytest.mark.usefixtures("preset")

CAPABILITY = "services/vpn"
SERVICE = "derper"
BIND_TIMEOUT = 60
DERP_PORT = 8443
STUN_PORT = 3478
DERP_PORTS = (("tcp", DERP_PORT), ("udp", STUN_PORT))
# The region of the DERP server in a tailnet's map.
REGION = 900
# The name of a DERP server without a hostname, which no DNS server
# knows.
UNNAMED_HOSTNAME = "orbyt.derp.internal"
CERTIFICATES = "/var/run/derper/certs"
KEPT = "/etc/derper"
DERPER_CAPABILITIES = frozenset({"CAP_NET_BIND_SERVICE"})
ACME_HOST = "derp.example.com"
ACME_STEM = f"/etc/ssl/acme/{ACME_HOST}"
# The event that acme.sh's wrapper sends for a certificate it issued.
ACME_ISSUED = """ubus call service event '{"type":"acme.issue","data":{}}'"""
MOVED_PORT = 41643
RELAY_OFF = frozendict({"relay_port": "", "relay_endpoints": ()})
# Ports that programs of every router hold, or einat's NAT.
HELD_TCP = ((80, "uhttpd"), (25000, "einat"))
HELD_UDP = ((53, "dnsmasq"), (25000, "einat"))


@dataclass(frozen=True, slots=True)
class Preset:
    """The relays as the router ships them."""

    pids: tuple[int, ...]
    shown: JSONObject
    ports: set[tuple[str, int]]


def _status(router: Router, part: str) -> JSONObject:
    """Return what the page shows of the ``node`` or of ``derp``."""
    return page_answer(router, LUCI_TAILSCALE, "status")[part]


@pytest.fixture(scope="module")
def preset(proxy: Online) -> Preset:
    """Return the relays as they are before any is enabled."""
    router = proxy.router
    return Preset(
        pids=tuple(router.pids(SERVICE).values()),
        shown=page_answer(router, LUCI_TAILSCALE, "status"),
        ports=relay_ports(router),
    )


def _set(router: Router, **settings: object) -> JSONObject:
    """Return the answer to new settings of the node."""
    return page_answer(router, LUCI_TAILSCALE, "set", {"settings": settings})


def _derp_set(router: Router, **settings: object) -> JSONObject:
    """Return the answer to new settings of the DERP server."""
    return page_answer(router, LUCI_TAILSCALE, "derp_set", {"settings": settings})


def _running(router: Router) -> JSONObject | None:
    """Return the DERP server as the page shows it, once it runs."""
    derp = _status(router, "derp")
    return derp if derp["running"] else None


@contextmanager
def _derp_server(router: Router, hostname: str = "") -> Generator[JSONObject]:
    """Have the DERP server on, its ports open, for the context."""
    try:
        assert _derp_set(router, enabled=True, hostname=hostname) == {"ok": True}
        shown = until(
            lambda: _running(router),
            timeout=BIND_TIMEOUT,
            what="derper",
            notes=lambda: [router.log(SERVICE)],
        )
        wait_relay_ports(router, *DERP_PORTS)
        yield shown
    finally:
        _derp_set(router, enabled=False, hostname="")
        until(
            lambda: not router.pids(SERVICE), timeout=BIND_TIMEOUT, what="derper's end"
        )
        wait_relay_ports(router)


@contextmanager
def _peer_relay(router: Router) -> Generator[None]:
    """Have Peer Relay on, its port open, for the context."""
    relay = {"relay_port": str(RELAY_PORT), "relay_endpoints": [RELAY_ENDPOINT]}
    try:
        assert _set(router, **relay) == {"ok": True}
        wait_relay_ports(router, ("udp", RELAY_PORT))
        yield
    finally:
        _set(router, **RELAY_OFF)
        wait_relay_ports(router)


def _digest(certificate: str) -> str:
    """Return the SHA-256 of a PEM certificate, as clients pin it."""
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificate)).hexdigest()


def _wait_served(online: Online, name: str, certificate: str, scratch: Path) -> None:
    """Wait until a client on the internet reaches the DERP server.

    It takes ``certificate`` for ``name``, and no other.
    """
    root = scratch / "derper.crt"
    root.write_text(certificate, encoding="utf-8")

    def seen() -> Seen:
        return online.network["inet"].probe(
            "tls",
            online.wan_address,
            *("--port", str(DERP_PORT), "--name", name),
            *("--root", str(root), "--path", "/derp/probe"),
        )

    until(
        lambda: seen().get("status") == HTTPStatus.OK,
        timeout=BIND_TIMEOUT,
        what="the DERP server's answer on the WAN",
        notes=lambda: [str(seen()), online.router.log(SERVICE)],
    )


def _nodes(derp: JSONObject) -> tuple[JSONObject, JSONObject]:
    """Return the server's node in Tailscale's and Headscale's map.

    The keys are in lower case, as Headscale spells them.
    """
    policy = json.loads(derp["map"]["tailscale"])
    regions = yaml.safe_load(derp["map"]["headscale"])["regions"]
    (tailscale,) = policy["derpMap"]["Regions"][str(REGION)]["Nodes"]
    (headscale,) = regions[REGION]["nodes"]
    return {name.lower(): value for name, value in tailscale.items()}, headscale


@spec(CAPABILITY, "DERP server for the tailnet", "The relays of a fresh install")
def test_the_relays_ship_off(preset: Preset) -> None:
    node, derp = preset.shown["node"], preset.shown["derp"]
    assert (preset.pids, preset.ports) == ((), set())
    assert derp["settings"]["enabled"] is False
    assert derp["settings"]["verify_clients"] is True
    assert (derp["served"], derp["map"]) == (None, None)
    assert (node["settings"]["relay_port"], node["relaying"]) == ("", False)


@spec(CAPABILITY, "DERP server for the tailnet", "Reached by the WAN's address")
def test_derp_serves_a_certificate_that_clients_pin(
    proxy: Online, tmp_path: Path
) -> None:
    router = proxy.router
    with _derp_server(router) as derp:
        served = derp["served"]
        assert (served["pinned"], served["hostname"]) == (True, UNNAMED_HOSTNAME)
        certificate = router.run(f"cat {CERTIFICATES}/{UNNAMED_HOSTNAME}.crt")
        digest = _digest(certificate)
        assert served["sha256"] == digest
        kept = f"{KEPT}/{UNNAMED_HOSTNAME}.pem"
        shown = router.run(f"openssl x509 -in {kept} -noout -text")
        assert "ASN1 OID: secp384r1" in shown
        assert "Not After : Dec 31 23:59:59 9999 GMT" in shown
        for node in _nodes(derp):
            assert node["hostname"] == UNNAMED_HOSTNAME
            assert node["ipv4"] == proxy.wan_address
            assert node["certname"] == f"sha256-raw:{digest}"

        # The internet reaches the server, and its STUN.
        _wait_served(proxy, UNNAMED_HOSTNAME, certificate, tmp_path)
        assert proxy.network["inet"].probe(
            "stun", proxy.wan_address, "--port", str(STUN_PORT)
        )["port"]
        router.run("/etc/init.d/firewall reload")
        assert relay_ports(router) == set(DERP_PORTS)

        # A restart leaves clients the certificate that they pinned.
        before = router.pids(SERVICE)
        assert page_answer(router, LUCI_TAILSCALE, "derp_restart") == {"ok": True}
        until(
            lambda: (pids := router.pids(SERVICE)) and pids != before,
            timeout=BIND_TIMEOUT,
            what="derper anew",
        )
        _wait_served(proxy, UNNAMED_HOSTNAME, certificate, tmp_path)


@spec(CAPABILITY, "DERP server for the tailnet", "Reached by a hostname")
def test_derp_takes_an_acme_certificate_once_issued(
    proxy: Online, tmp_path: Path
) -> None:
    router = proxy.router
    with _derp_server(router, ACME_HOST) as derp:
        try:
            # Until a certificate is issued, one of the router's own.
            assert derp["served"]["pinned"]
            own = router.run(f"cat {CERTIFICATES}/{ACME_HOST}.crt")
            _wait_served(proxy, ACME_HOST, own, tmp_path)
            router.run(
                f"mkdir -p {ACME_STEM.rpartition('/')[0]}"
                " && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-384"
                f" -nodes -days 90 -subj /CN={ACME_HOST}"
                f" -addext subjectAltName=DNS:{ACME_HOST}"
                f" -keyout {ACME_STEM}.key -out {ACME_STEM}.fullchain.crt 2>/dev/null"
            )
            issued = router.run(f"cat {ACME_STEM}.fullchain.crt")
            router.run(ACME_ISSUED)
            _wait_served(proxy, ACME_HOST, issued, tmp_path)
            shown = _status(router, "derp")
            assert not shown["served"]["pinned"]
            assert shown["served"]["sha256"] == _digest(issued)
            # A name that DNS and the public CAs vouch for: neither an
            # address nor a pinned certificate.
            for node in _nodes(shown):
                assert node["hostname"] == ACME_HOST
                assert node.keys().isdisjoint({"ipv4", "ipv6", "certname"})
        finally:
            router.run(f"rm -f {ACME_STEM}.*")


@spec(CAPABILITY, "Relay ports of their own", "The DERP server on a held port")
def test_derp_is_refused_a_port_in_use(proxy: Online) -> None:
    router = proxy.router
    before = _status(router, "derp")["settings"]
    held = (
        *(({"port": str(port)}, holder) for port, holder in HELD_TCP),
        *(({"stun_port": str(port)}, holder) for port, holder in HELD_UDP),
    )
    for settings, holder in held:
        answer = _derp_set(router, enabled=True, **settings)
        assert answer["error"] == "derp_settings", settings
        assert holder in answer["output"], settings
    derp = _status(router, "derp")
    assert (derp["settings"], derp["running"]) == (before, False)
    assert relay_ports(router) == set()


@spec(
    CAPABILITY,
    "derper with a relay's capabilities alone",
    "Inspect derper's privileges",
)
def test_derper_holds_a_relay_s_capabilities_alone(proxy: Online) -> None:
    router = proxy.router
    with _derp_server(router):
        uid = user_id(router, SERVICE)
        assert uid != 0
        held = privileges(router, daemon(router, SERVICE))
        assert held.users == (uid,) * 4
        assert held.effective == held.permitted == DERPER_CAPABILITIES
        assert held.bounding == held.ambient == DERPER_CAPABILITIES
        assert held.no_new_privs
        # It reads the keys that root keeps for it, and changes none.
        keys = (f"{KEPT}/derper.key", f"{CERTIFICATES}/{UNNAMED_HOSTNAME}.key")
        for shown in router.run(f"ls -l {shlex.join(keys)}").splitlines():
            mode, _, owner, group, *_ = shown.split()
            assert (mode, owner, group) == ("-rw-r-----", "root", SERVICE), shown


@spec(CAPABILITY, "Peer Relay for the tailnet", "Enabled and disabled from the page")
def test_peer_relay_from_the_page(proxy: Online, tailnet: Tailnet) -> None:
    router = proxy.router
    before = _status(router, "node")["settings"]
    with _peer_relay(router):
        shown = _status(router, "node")
        assert shown["relaying"]
        assert shown["settings"] == {
            **before,
            "relay_port": str(RELAY_PORT),
            "relay_endpoints": [RELAY_ENDPOINT],
        }
        got = json.loads(router.run("tailscale get --json"))
        assert str(got["relay-server-port"]) == str(RELAY_PORT)
        assert got["relay-server-static-endpoints"] == RELAY_ENDPOINT
        (grant,) = json.loads(shown["grant"])["grants"]
        assert grant["dst"] == [tailnet.router_address]
        router.run("/etc/init.d/firewall reload")
        assert relay_ports(router) == {("udp", RELAY_PORT)}
    assert _status(router, "node")["settings"] == before


@spec(CAPABILITY, "Peer Relay for the tailnet", "Moved and restarted by other hands")
def test_peer_relay_s_port_follows_tailscaled(proxy: Online, tailnet: Tailnet) -> None:
    router = proxy.router
    with _peer_relay(router):
        router.run(f"tailscale set --relay-server-port={MOVED_PORT}")
        wait_relay_ports(router, ("udp", MOVED_PORT))
        try:
            # As in a reboot: nobody touches the settings.
            router.run("/etc/init.d/tailscale stop")
            wait_relay_ports(router)
        finally:
            router.run("/etc/init.d/tailscale start")
            until(
                tailnet.is_reachable,
                timeout=TAILSCALE_TIMEOUT,
                what="the router back in the tailnet",
            )
        wait_relay_ports(router, ("udp", MOVED_PORT))


@spec(CAPABILITY, "Relay ports of their own", "Peer Relay on a held port")
def test_peer_relay_is_refused_a_port_in_use(proxy: Online, tailnet: Tailnet) -> None:
    del tailnet  # logged in
    router = proxy.router
    before = _status(router, "node")["settings"]
    with _derp_server(router):
        for port, holder in (*HELD_UDP, (STUN_PORT, SERVICE)):
            answer = _set(router, relay_port=str(port))
            assert answer["error"] == "relay_port", port
            assert holder in answer["output"], port
        assert _status(router, "node")["settings"] == before
        assert relay_ports(router) == set(DERP_PORTS)
    with _peer_relay(router):
        answer = _derp_set(router, enabled=True, stun_port=str(RELAY_PORT))
        assert answer["error"] == "derp_settings"
        assert "tailscaled" in answer["output"]
