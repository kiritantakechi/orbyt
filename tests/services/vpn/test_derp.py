"""services/vpn: native DERP and STUN relay server on the router.

Exercises ``derper`` default-disabled boot state, Dual-Mode TLS staging
(persisted ECDSA P-384 self-signed certificates with ``sha256-raw:``
pinning and automatic ACME certificate adoption on ``acme.issue``),
dynamic ``fw4`` WAN port set reconciliation, ``ujail`` capability
isolation, and port-collision rejection via ``luci.tailscale``.
"""

import json
import re
import shlex
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
import yaml

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_TAILSCALE, page_answer
from orbyt_tests.device.privileges import daemon, privileges, user_id
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Mapping

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.services.online import Online

CAPABILITY = "services/vpn"
SERVICE = "derper"
DERP_PORT = 8443
STUN_PORT = 3478
RELAY_PORT = "41642"
ACME_HOST = "derp.example.com"
ACME_DIR = "/etc/ssl/acme"
ACME_CERT = f"{ACME_DIR}/{ACME_HOST}.fullchain.crt"
ACME_KEY = f"{ACME_DIR}/{ACME_HOST}.key"
BIND_TIMEOUT = 60
DERPER_CAPABILITIES = frozenset({"CAP_NET_BIND_SERVICE"})
DEFAULT_DERP: Mapping[str, object] = frozendict(
    {
        "enabled": False,
        "hostname": "",
        "port": DERP_PORT,
        "stun": True,
        "stun_port": STUN_PORT,
        "verify_clients": True,
        "region_id": 900,
        "region_code": "orbyt",
        "region_name": "Orbyt",
    }
)
SET_ELEMENTS = re.compile(r"elements = \{([^}]*)\}")
TLS_PROBE = """\
import hashlib, json, socket, ssl, sys

host, port, sni = sys.argv[1], int(sys.argv[2]), sys.argv[3]
context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
context.check_hostname = False
context.verify_mode = ssl.CERT_NONE
try:
    with (
        socket.create_connection((host, port), timeout=5) as raw,
        context.wrap_socket(raw, server_hostname=sni) as tls_sock,
        tls_sock.makefile("rb") as stream,
    ):
        der = tls_sock.getpeercert(binary_form=True)
        assert der is not None
        req = f"GET /derp HTTP/1.1\\r\\nHost: {sni}\\r\\nConnection: close\\r\\n\\r\\n"
        tls_sock.sendall(req.encode())
        line = stream.readline().decode("ascii", errors="replace").strip()
except OSError as exc:
    print(json.dumps({"ok": False, "error": str(exc)}))
else:
    print(json.dumps({
        "ok": line.startswith("HTTP/1.1 "),
        "sha256": hashlib.sha256(der).hexdigest(),
        "status_line": line,
    }))
"""


@dataclass(frozen=True, slots=True)
class Preset:
    """Initial DERP UCI, daemon, and firewall set state on boot."""

    uci_enabled: str
    pids: tuple[int, ...]
    derp: JSONObject
    tcp_ports: frozenset[int]
    udp_ports: frozenset[int]
    restart_when_disabled: JSONObject


def _relay_set(router: Router, name: str) -> set[int]:
    """Return numeric ports present in ``fw4``'s relay set ``name``."""
    listed = router.run(f"nft -n list set inet fw4 {shlex.quote(name)}")
    found = SET_ELEMENTS.search(listed)
    if found is None:
        return set()
    return {int(token) for token in found.group(1).split(",") if token.strip()}


def _derp_running(router: Router) -> JSONObject | None:
    """Return ``status['derp']`` once ``derper`` is running."""
    derp = page_answer(router, LUCI_TAILSCALE, "status")["derp"]
    return derp if derp["enabled"] and derp["running"] else None


def _disable_derp(router: Router) -> None:
    """Restore ``DEFAULT_DERP`` disabled state and await daemon stop."""
    page_answer(router, LUCI_TAILSCALE, "derp_set", DEFAULT_DERP)
    until(
        lambda: not router.pids(SERVICE),
        timeout=BIND_TIMEOUT,
        what="derper stopped",
    )


def _tls_sha256(inet: Netns, host: str, port: int, sni: str) -> str | None:
    """Connect over TLS to ``/derp`` and return the leaf digest."""
    raw = inet.run(sys.executable, "-c", TLS_PROBE, host, str(port), sni)
    parsed = json.loads(raw)
    return str(parsed["sha256"]) if parsed.get("ok") else None


def _write_acme_cert(router: Router, host: str) -> str:
    """Issue an ECDSA P-384 cert in ``/etc/ssl/acme`` on ``router``."""
    router.run(
        f"mkdir -p {ACME_DIR}"
        " && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-384"
        f" -nodes -days 90 -subj {shlex.quote(f'/CN={host}')}"
        " -addext extendedKeyUsage=serverAuth"
        f" -addext {shlex.quote(f'subjectAltName=DNS:{host}')}"
        f" -keyout {shlex.quote(ACME_KEY)} -out {shlex.quote(ACME_CERT)} 2>/dev/null"
        f" && chmod 0600 {shlex.quote(ACME_KEY)} && chmod 0644 {shlex.quote(ACME_CERT)}"
    )
    fp = router.run(
        f"openssl x509 -in {shlex.quote(ACME_CERT)} -noout -fingerprint -sha256"
    )
    _, digest = fp.strip().split("=", 1)
    return digest.replace(":", "").lower()


@pytest.fixture(scope="module")
def preset(proxy: Online) -> Preset:
    """Capture default DERP state before any test enables ``derper``."""
    router = proxy.router
    return Preset(
        uci_enabled=router.run("uci get derper.config.enabled"),
        pids=tuple(router.pids(SERVICE).values()),
        derp=page_answer(router, LUCI_TAILSCALE, "status")["derp"],
        tcp_ports=frozenset(_relay_set(router, "tailscale_relay_tcp")),
        udp_ports=frozenset(_relay_set(router, "tailscale_relay_udp")),
        restart_when_disabled=page_answer(router, LUCI_TAILSCALE, "derp_restart"),
    )


@spec(
    CAPABILITY,
    "Tailscale DERP relay",
    "DERP ships disabled with empty firewall sets",
)
def test_derp_ships_disabled_with_empty_firewall_sets(preset: Preset) -> None:
    assert preset.uci_enabled == "0"
    assert preset.pids == ()
    assert (
        preset.derp["enabled"],
        preset.derp["running"],
        preset.derp["snippets"],
    ) == (False, False, None)
    assert preset.tcp_ports == frozenset()
    assert preset.udp_ports == frozenset()
    assert preset.restart_when_disabled == {"error": "derp_disabled"}


@spec(
    CAPABILITY,
    "Tailscale DERP relay",
    "Self-signed DERP serves TLS with fingerprint pinning",
)
def test_self_signed_derp_serves_tls_with_fingerprint_pinning(
    proxy: Online, preset: Preset
) -> None:
    del preset  # read before the first DERP change
    router = proxy.router
    inet = proxy.network["inet"]
    enabled = {**DEFAULT_DERP, "enabled": True}
    try:
        assert page_answer(router, LUCI_TAILSCALE, "derp_set", enabled) == {"ok": True}
        derp = until(
            lambda: _derp_running(router),
            timeout=BIND_TIMEOUT,
            what="derper running with self-signed TLS",
        )
        hostname = str(derp["hostname"])
        sha256 = str(derp["sha256"])
        cert_name = f"sha256-raw:{sha256}"
        assert hostname.endswith(".derp.internal")
        assert derp["mode"] == "self_signed"
        assert len(sha256) == 64
        assert derp["cert_name"] == cert_name
        cert_text = router.run(
            f"openssl x509 -in /var/run/derper/certs/{shlex.quote(hostname)}.crt"
            " -noout -text"
        )
        assert "ASN1 OID: secp384r1" in cert_text
        assert _relay_set(router, "tailscale_relay_tcp") == {DERP_PORT}
        assert _relay_set(router, "tailscale_relay_udp") == {STUN_PORT}

        snippets = derp["snippets"]
        ts_node = json.loads(snippets["tailscale"])["derpMap"]["Regions"]["900"][
            "Nodes"
        ][0]
        assert ts_node["HostName"] == hostname
        assert ts_node["IPv4"] == proxy.wan_address
        assert ts_node["CertName"] == cert_name
        hs_node = yaml.safe_load(snippets["headscale"])["regions"][900]["nodes"][0]
        assert hs_node["hostname"] == hostname
        assert hs_node["ipv4"] == proxy.wan_address
        assert hs_node["certname"] == cert_name

        served_sha = until(
            lambda: _tls_sha256(inet, proxy.wan_address, DERP_PORT, hostname),
            timeout=BIND_TIMEOUT,
            what="TLS answer from derper on WAN",
        )
        assert served_sha == sha256

        # Dynamic relay sets survive a full fw4 reload.
        router.run("/etc/init.d/firewall reload")
        assert _relay_set(router, "tailscale_relay_tcp") == {DERP_PORT}
        assert _relay_set(router, "tailscale_relay_udp") == {STUN_PORT}

        # derp_restart restarts the daemon and preserves the digest.
        previous_pid = daemon(router, SERVICE)
        assert page_answer(router, LUCI_TAILSCALE, "derp_restart") == {"ok": True}
        until(
            lambda: _derp_running(router) and daemon(router, SERVICE) != previous_pid,
            timeout=BIND_TIMEOUT,
            what="restarted derper instance",
        )
        restarted_sha = until(
            lambda: _tls_sha256(inet, proxy.wan_address, DERP_PORT, hostname),
            timeout=BIND_TIMEOUT,
            what="TLS answer after derp_restart",
        )
        assert restarted_sha == sha256
    finally:
        _disable_derp(router)
    assert router.run("uci get derper.config.enabled") == "0"
    assert router.returncode("/etc/init.d/derper enabled") == 0
    assert _relay_set(router, "tailscale_relay_tcp") == set()
    assert _relay_set(router, "tailscale_relay_udp") == set()


@spec(
    CAPABILITY,
    "derper with a relay's capabilities alone",
    "Inspect derper's privileges",
)
def test_derper_holds_a_relay_s_capabilities_alone(
    proxy: Online, preset: Preset
) -> None:
    del preset
    router = proxy.router
    try:
        assert page_answer(
            router, LUCI_TAILSCALE, "derp_set", {**DEFAULT_DERP, "enabled": True}
        ) == {"ok": True}
        until(
            lambda: _derp_running(router),
            timeout=BIND_TIMEOUT,
            what="derper running",
        )
        pid = daemon(router, SERVICE)
        uid = user_id(router, SERVICE)
        gid = int(router.run(f"id -g {SERVICE}"))
        assert uid != 0
        assert gid != 0
        held = privileges(router, pid)
        assert held.users == (uid,) * 4
        status = router.run(f"cat /proc/{pid}/status")
        fields = dict(line.split(":", 1) for line in status.splitlines() if ":" in line)
        gids = tuple(int(group) for group in fields["Gid"].split())
        assert gids == (gid,) * 4
        assert (
            held.ambient
            == held.effective
            == held.permitted
            == held.bounding
            == DERPER_CAPABILITIES
        )
        assert held.no_new_privs
    finally:
        _disable_derp(router)


@spec(
    CAPABILITY,
    "Tailscale DERP relay",
    "ACME certificate replaces self-signed DERP automatically",
)
def test_acme_certificate_replaces_self_signed_derp_automatically(
    proxy: Online, preset: Preset
) -> None:
    del preset
    router = proxy.router
    inet = proxy.network["inet"]
    configured = {**DEFAULT_DERP, "enabled": True, "hostname": ACME_HOST}
    router.run(f"rm -f {shlex.quote(ACME_DIR)}/{ACME_HOST}.*")
    try:
        assert page_answer(router, LUCI_TAILSCALE, "derp_set", configured) == {
            "ok": True
        }
        initial = until(
            lambda: _derp_running(router),
            timeout=BIND_TIMEOUT,
            what="self-signed derper before ACME issuance",
        )
        assert initial["mode"] == "self_signed"
        initial_sha = str(initial["sha256"])
        assert (
            until(
                lambda: _tls_sha256(inet, proxy.wan_address, DERP_PORT, ACME_HOST),
                timeout=BIND_TIMEOUT,
                what="initial self-signed TLS on WAN",
            )
            == initial_sha
        )

        # Stage a valid ACME certificate and fire acme.issue so derper's
        # procd raw trigger restages and reloads TLS automatically.
        acme_sha = _write_acme_cert(router, ACME_HOST)
        assert acme_sha != initial_sha
        router.run("ubus send acme.issue '{}'")

        until(
            lambda: (
                (derp := _derp_running(router)) is not None
                and derp["mode"] == "acme"
                and _tls_sha256(inet, proxy.wan_address, DERP_PORT, ACME_HOST)
                == acme_sha
            ),
            timeout=BIND_TIMEOUT,
            what="derper serving the ACME certificate",
        )
        derp = page_answer(router, LUCI_TAILSCALE, "status")["derp"]
        assert derp["mode"] == "acme"
        assert not derp["cert_name"]
        assert derp["sha256"] == acme_sha
        snippets = derp["snippets"]
        ts_node = json.loads(snippets["tailscale"])["derpMap"]["Regions"]["900"][
            "Nodes"
        ][0]
        assert ts_node["HostName"] == ACME_HOST
        assert "CertName" not in ts_node
        assert "IPv4" not in ts_node
        assert "sha256-raw:" not in snippets["headscale"]
    finally:
        router.run(f"rm -f {shlex.quote(ACME_DIR)}/{ACME_HOST}.*")
        _disable_derp(router)


@spec(CAPABILITY, "Tailscale DERP relay", "Reject a conflicting DERP port")
def test_reject_a_conflicting_derp_port(proxy: Online, preset: Preset) -> None:
    del preset
    router = proxy.router
    before_node = page_answer(router, LUCI_TAILSCALE, "status")["settings"]
    try:
        assert page_answer(
            router,
            LUCI_TAILSCALE,
            "set",
            {**before_node, "relay_port": RELAY_PORT},
        ) == {"ok": True}
        conflicting = (
            {**DEFAULT_DERP, "enabled": True, "port": 25000},
            {**DEFAULT_DERP, "enabled": True, "port": 80},
            {**DEFAULT_DERP, "enabled": True, "port": 22},
            {**DEFAULT_DERP, "enabled": True, "stun_port": 53},
            {**DEFAULT_DERP, "enabled": True, "stun_port": 25000},
            {**DEFAULT_DERP, "enabled": True, "stun_port": int(RELAY_PORT)},
        )
        for bad in conflicting:
            answer = page_answer(router, LUCI_TAILSCALE, "derp_set", bad)
            assert answer["error"] == "derp_port", (bad, answer)
        derp = page_answer(router, LUCI_TAILSCALE, "status")["derp"]
        assert (derp["enabled"], derp["running"]) == (False, False)
        assert router.pids(SERVICE) == {}
        assert _relay_set(router, "tailscale_relay_tcp") == set()
        assert _relay_set(router, "tailscale_relay_udp") == set()
    finally:
        page_answer(router, LUCI_TAILSCALE, "set", before_node)
        _disable_derp(router)
