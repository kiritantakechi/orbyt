"""derper's service: its settings, certificate and command line.

``orbyt-derper-prepare``, the init script and their ucode modules run on
a stand-in for the router (orbyt_tests.model.fake_tailscale).
"""

import json
import shlex
import shutil
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model import process
from orbyt_tests.model.fake_tailscale import ESTABLISHED

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.model.fake_tailscale import Router

PREPARE = "usr/libexec/orbyt-derper-prepare"
SERVICE = "etc/init.d/derper"
STATE = "var/run/derper/state.json"
CERTS = "var/run/derper/certs"
KEPT = "etc/derper"
NODE_KEY = f"{KEPT}/derper.key"
UNNAMED = "orbyt.derp.internal"
HOST = "derp.example.com"
# The settings that a router ships with.
SHIPPED = frozendict(
    {
        "enabled": False,
        "hostname": "",
        "port": 8443,
        "stun": True,
        "stun_port": 3478,
        "verify_clients": True,
        "region_id": 900,
        "region_code": "orbyt",
        "region_name": "Orbyt",
    }
)


def _state(router: Router) -> JSONObject | None:
    """Return what derper is set to serve."""
    path = router.root / STATE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _prepared(router: Router) -> JSONObject:
    """Return the state after a preparation that succeeds."""
    result = router.result(PREPARE)
    assert result.returncode == 0, result.stderr
    state = _state(router)
    assert state is not None
    return state


def _refusal(router: Router) -> str:
    """Return why a preparation fails, which leaves nothing to serve."""
    result = router.result(PREPARE)
    assert (result.returncode, result.stdout, _state(router)) == (1, "", None)
    return result.stderr.removesuffix("\n")


def _settings(router: Router) -> JSONObject:
    """Return the settings as every program reads them."""
    return router.evaluate(
        "import { cursor } from 'uci'; import { derp_config } from 'tailscale.derp';"
        "printf('%J', derp_config(cursor()));"
    )


def _digest(certificate: Path) -> str:
    """Return the SHA-256 digest of ``certificate``."""
    said = process.run(
        "openssl", "x509", "-in", certificate, "-noout", "-fingerprint", "-sha256"
    )
    return said.strip().partition("=")[2].replace(":", "").lower()


def _issue(router: Router, stem: str, san: str, *options: str) -> str:
    """Put an ACME certificate for ``san`` there; return its digest."""
    base = router.root / "etc/ssl/acme" / stem
    process.run(
        *("openssl", "req", "-x509", "-newkey", "ec"),
        *("-pkeyopt", "ec_paramgen_curve:P-384", "-nodes", "-subj", "/CN=acme"),
        *("-addext", f"subjectAltName=DNS:{san}", *options),
        *("-keyout", f"{base}.key", "-out", f"{base}.fullchain.crt"),
    )
    return _digest(router.root / f"etc/ssl/acme/{stem}.fullchain.crt")


def _procd(router: Router) -> list[list[str]]:
    """Return what the init script told procd, by function and words."""
    return [shlex.split(line) for line in router.read("procd").splitlines()]


def test_the_settings_read_as_they_ship(router: Router) -> None:
    assert _settings(router) == SHIPPED


def test_flags_and_names_read_as_openwrt_reads_them(router: Router) -> None:
    router.configure(enabled="on", stun="no", verify_clients="maybe", hostname=HOST)
    assert _settings(router) == {
        **SHIPPED,
        "enabled": True,
        "stun": False,
        "verify_clients": None,
        "hostname": HOST,
    }
    router.configure(hostname=HOST.upper(), port="http")
    settings = _settings(router)
    assert (settings["hostname"], settings["port"]) == (HOST, None)


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("enabled", "maybe"),
        ("hostname", "198.51.100.2"),
        ("hostname", "*.example.com"),
        ("hostname", "bad_host.example.com"),
        ("hostname", f"{'a' * 64}.example.com"),
        ("port", "0"),
        ("port", "80x"),
        ("stun_port", "65536"),
        ("verify_clients", "maybe"),
        ("region_id", "899"),
        ("region_id", "65536"),
        ("region_code", "-bad code"),
        ("region_name", "   "),
        ("region_name", "x" * 65),
    ],
)
def test_derper_does_not_start_with_a_malformed_setting(
    router: Router, option: str, value: str
) -> None:
    router.configure(enabled="1")
    _prepared(router)
    router.configure(**{option: value})
    assert _refusal(router) == f"the setting {option} is not valid"


def test_derper_does_not_start_on_a_port_in_use(router: Router) -> None:
    router.listen("tcp", 443, "uhttpd")
    router.listen("udp", 3478, "tailscaled")
    router.configure(enabled="1", port="443", stun="0")
    assert _refusal(router) == "TCP port 443 is in use by uhttpd"
    router.configure(port="8443", stun="1")
    assert _refusal(router) == "UDP port 3478 is in use by tailscaled"
    # A port that is not served need not be free.
    router.configure(stun="0")
    assert _prepared(router)["stun_port"] is None


def test_a_disabled_server_leaves_nothing_to_serve(router: Router) -> None:
    router.configure(enabled="1")
    _prepared(router)
    # Whatever else is set.
    router.configure(enabled="0", port="0")
    result = router.result(PREPARE)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert _state(router) is None


def test_the_router_signs_one_certificate_that_never_expires(router: Router) -> None:
    router.configure(enabled="1")
    state = _prepared(router)
    certificate = router.root / CERTS / f"{UNNAMED}.crt"
    digest = _digest(certificate)
    assert state == {
        "hostname": UNNAMED,
        "port": 8443,
        "stun_port": 3478,
        "pinned": True,
        "sha256": digest,
        "not_after": "9999-12-31T23:59:59Z",
    }
    text = process.run("openssl", "x509", "-in", certificate, "-noout", "-text")
    for said in (
        "ASN1 OID: secp384r1",
        f"DNS:{UNNAMED}",
        "TLS Web Server Authentication",
    ):
        assert said in text
    # Who takes the certificate to a client does not take the key along.
    assert "PRIVATE KEY" not in certificate.read_text(encoding="utf-8")
    # Clients pinned its fingerprint: a reboot leaves it as it is, and
    # so does an openssl that fails.
    shutil.rmtree(router.root / "var/run/derper")
    assert _prepared(router)["sha256"] == digest
    kept = router.read(f"{KEPT}/{UNNAMED}.pem")
    router.command("bin/openssl", "#!/bin/sh\nexit 1\n")
    assert _refusal(router) == f"cannot read {router.root}/{KEPT}/{UNNAMED}.pem"
    router.configure(hostname=HOST)
    assert _refusal(router) == f"cannot make a certificate for {HOST}"
    assert router.names(KEPT) == ["derper.key", f"{UNNAMED}.pem"]
    assert router.read(f"{KEPT}/{UNNAMED}.pem") == kept


def test_the_node_key_is_made_once(router: Router) -> None:
    router.configure(enabled="1")
    _prepared(router)
    kept = router.read(NODE_KEY)
    # A Curve25519 key, clamped.
    secret = bytes.fromhex(json.loads(kept)["PrivateKey"].removeprefix("privkey:"))
    assert len(secret) == 32
    assert (secret[0] & 0x07, secret[31] & 0xC0) == (0, 0x40)
    _prepared(router)
    assert router.read(NODE_KEY) == kept


def test_derper_s_group_alone_reads_its_keys(router: Router) -> None:
    router.configure(enabled="1")
    _prepared(router)
    for name in (NODE_KEY, f"{KEPT}/{UNNAMED}.pem", f"{CERTS}/{UNNAMED}.key"):
        assert (router.root / name).stat().st_mode & 0o777 == 0o640, name
    for name in (KEPT, "var/run/derper", CERTS):
        assert (router.root / name).stat().st_mode & 0o777 == 0o750, name


def test_an_upgrade_keeps_what_clients_know_the_server_by(router: Router) -> None:
    router.configure(enabled="1")
    _prepared(router)
    kept = router.read("lib/upgrade/keep.d/orbyt-tailscale").splitlines()
    assert [name.strip("/") for name in kept] == [KEPT]


def test_a_power_cut_leaves_what_is_kept_whole_or_absent(router: Router) -> None:
    # Each sync notes what is to take a name that is still free.
    router.command(
        "bin/sync",
        "#!/bin/sh\n"
        'mkdir -p "${ROUTER}/synced"\n'
        f'for new in "${{ROUTER}}/{KEPT}"/*.new; do\n'
        '    [ -e "${new%.new}" ] || cp "${new}" "${ROUTER}/synced/" 2>/dev/null\n'
        "done\n"
        "true\n",
    )
    router.configure(enabled="1")
    _prepared(router)
    kept = router.names(KEPT)
    assert router.names("synced") == [f"{name}.new" for name in kept]
    for name in kept:
        assert router.read(f"synced/{name}.new") == router.read(f"{KEPT}/{name}"), name


def test_an_acme_certificate_that_covers_the_hostname_is_preferred(
    router: Router,
) -> None:
    router.configure(enabled="1", hostname=HOST)
    own = _prepared(router)
    assert (own["hostname"], own["pinned"]) == (HOST, True)
    wildcard = _issue(router, "*.example.com", "*.example.com")
    served = _prepared(router)
    assert (served["pinned"], served["sha256"]) == (False, wildcard)
    exact = _issue(router, HOST, HOST)
    assert _prepared(router)["sha256"] == exact
    # A wildcard covers one label; what was served before is gone.
    deep = f"deep.{HOST}"
    router.configure(hostname=deep)
    assert _prepared(router)["pinned"]
    assert router.names(CERTS) == [f"{deep}.crt", f"{deep}.key"]


def test_an_acme_certificate_expired_or_of_another_key_is_passed_over(
    router: Router,
) -> None:
    router.configure(enabled="1", hostname=HOST)
    long_ago = ("-not_before", "20200101000000Z", "-not_after", "20210101000000Z")
    _issue(router, HOST, HOST, *long_ago)
    assert _prepared(router)["pinned"]
    _issue(router, HOST, HOST)
    assert not _prepared(router)["pinned"]
    _issue(router, "other", "other.example.com")
    acme = router.root / "etc/ssl/acme"
    shutil.copy(acme / "other.key", acme / f"{HOST}.key")
    assert _prepared(router)["pinned"]


def test_the_service_runs_derper_with_what_is_prepared(router: Router) -> None:
    router.configure(enabled="1", port="443", verify_clients="0")
    assert router.result(SERVICE, "start").returncode == 0
    told = _procd(router)
    (command,) = (words for words in told if words[1:2] == ["command"])
    assert command[2:] == [
        f"{router.root}/usr/sbin/derper",
        f"-c={router.root}/{NODE_KEY}",
        f"-hostname={UNNAMED}",
        "-certmode=manual",
        f"-certdir={router.root}/{CERTS}",
        "-a=:443",
        "-http-port=-1",
        "-home=blank",
        "-stun=true",
        "-stun-port=3478",
        "-verify-clients=false",
    ]
    ports = [
        words[2] for words in told if words[:2] == ["json_add_string", "dest_port"]
    ]
    assert ports == ["443", "3478"]
    router.configure(stun="0")
    assert router.result(SERVICE, "reload").returncode == 0
    told = _procd(router)
    assert ["json_add_string", "dest_port", "3478"] not in told
    # Nothing runs, nor opens a port, while derper is off.
    router.configure(enabled="0")
    assert router.result(SERVICE, "restart").returncode == 0
    assert _procd(router) == []


@pytest.mark.parametrize(
    ("table", "port", "holder", "answer"),
    [
        ("tcp", 80, "uhttpd", "TCP port 80 is in use by uhttpd"),
        ("tcp", 445, None, "TCP port 445 is in use by the kernel"),
        ("udp6", 53, "dnsmasq", "UDP port 53 is in use by dnsmasq"),
        ("tcp6", 8443, "derper", None),
    ],
)
def test_a_port_in_use_names_its_holder(
    router: Router, table: str, port: int, holder: str | None, answer: str | None
) -> None:
    router.listen(table, port, holder)
    used = table.removesuffix("6")
    other = "udp" if used == "tcp" else "tcp"
    assert router.evaluate(
        "import { port_conflict } from 'tailscale.ports';"
        f"printf('%J', map([ '{used}', '{other}' ],"
        f" (proto) => port_conflict(proto, {port}, 'derper')));"
    ) == [answer, None]


def test_a_connection_does_not_hold_its_port(router: Router) -> None:
    router.listen("tcp", 8443, "curl", ESTABLISHED)
    router.configure(enabled="1")
    assert _prepared(router)["port"] == 8443


@pytest.mark.parametrize(
    ("enabled", "taken"), [("1", True), ("on", True), ("0", False), ("off", False)]
)
def test_einat_s_range_is_taken_while_einat_is_enabled(
    router: Router, enabled: str, *, taken: bool
) -> None:
    router.write(
        "etc/config/einat",
        f"config einat 'config'\n\toption enabled '{enabled}'\n"
        "\toption ports '20000-29999 40000'\n",
    )
    ports = (19999, 20000, 29999, 30000, 40000)
    said = {
        20000: "UDP port 20000 is in einat's range 20000-29999",
        29999: "UDP port 29999 is in einat's range 20000-29999",
        40000: "UDP port 40000 is in einat's range 40000",
    }
    assert router.evaluate(
        "import { port_conflict } from 'tailscale.ports';"
        f"printf('%J', map({list(ports)}, (port) => port_conflict('udp', port)));"
    ) == [said.get(port) if taken else None for port in ports]
