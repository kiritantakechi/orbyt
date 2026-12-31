"""Unit tests of Tailscale Peer Relay and local DERP ucode helpers.

Exercises ``tailscale.relay``, ``orbyt-derper-prepare``, and
``orbyt-tailscale-firewall`` hermetically with the OpenWrt ``ucode``
interpreter and environment-variable overrides.
"""

import json
import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from orbyt_tests.model import process
from orbyt_tests.model.repository import FEED_DIR

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Mapping

DERPER_FILES = FEED_DIR / "net" / "orbyt-derper" / "files"
MODULE_GLOB = str(DERPER_FILES / "usr" / "share" / "ucode" / "*.uc")
PREPARE = DERPER_FILES / "usr" / "libexec" / "orbyt-derper-prepare"
FIREWALL = DERPER_FILES / "usr" / "libexec" / "orbyt-tailscale-firewall"
FIREWALL_INCLUDE = DERPER_FILES / "usr" / "share" / "orbyt-derper" / "firewall.include"
UCI_DEFAULTS = DERPER_FILES / "etc" / "uci-defaults" / "84-orbyt-derper"

# Baseline router UCI configuration covering reserved TCP/UDP listeners
# and einat's default full-cone NAT range.
BASE_UCI: frozendict[str, str] = frozendict(
    {
        "system": "config system\n\toption hostname 'orbyt-gw'\n",
        "dropbear": "config dropbear\n\toption Port '22'\n",
        "uhttpd": (
            "config uhttpd 'main'\n"
            "\tlist listen_http '0.0.0.0:80'\n"
            "\tlist listen_http '[::]:80'\n"
        ),
        "ksmbd": "config globals\n\toption enabled '1'\n",
        "network": (
            "config interface 'wg0'\n"
            "\toption proto 'wireguard'\n"
            "\toption listen_port '51820'\n"
        ),
        "tailscale": "config settings 'settings'\n\toption port '41641'\n",
        "einat": (
            "config einat 'config'\n"
            "\toption enabled '1'\n"
            "\toption ports '20000-29999'\n"
        ),
        "derper": (
            "config derper 'config'\n"
            "\toption enabled '0'\n"
            "\toption hostname ''\n"
            "\toption port '8443'\n"
            "\toption stun '1'\n"
            "\toption stun_port '3478'\n"
            "\toption verify_clients '1'\n"
            "\toption region_id '900'\n"
            "\toption region_code 'orbyt'\n"
            "\toption region_name 'Orbyt'\n"
        ),
    }
)


def _write_uci(config_dir: Path, overrides: Mapping[str, str] = frozendict()) -> Path:
    """Write ``BASE_UCI`` and ``overrides`` into ``config_dir``."""
    config_dir.mkdir(parents=True, exist_ok=True)
    for name, content in (dict(BASE_UCI) | dict(overrides)).items():
        (config_dir / name).write_text(content, encoding="utf-8")
    return config_dir


def _fake_tailscale(
    directory: Path,
    *,
    backend_state: str = "Running",
    relay_port: int | str | None = None,
) -> Path:
    """Create a stand-in ``tailscale`` reporting state and relay."""
    directory.mkdir(parents=True, exist_ok=True)
    status_json = json.dumps({"BackendState": backend_state})
    get_payload: dict[str, object] = {}
    if relay_port is not None:
        get_payload["relay-server-port"] = relay_port
    get_json = json.dumps(get_payload)
    binary = directory / "tailscale"
    binary.write_text(
        "#!/bin/sh\n"
        'case "$1 $2" in\n'
        f"  'status --json') printf '%s\\n' '{status_json}' ;;\n"
        f"  'get --json') printf '%s\\n' '{get_json}' ;;\n"
        "  *) exit 1 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    binary.chmod(0o755)
    return binary


def _fake_nft(directory: Path, *, sets_exist: bool = True) -> tuple[Path, Path]:
    """Create a stand-in ``nft`` recording atomic ``-f -`` batches."""
    directory.mkdir(parents=True, exist_ok=True)
    batch_log = directory / "nft.batch"
    list_rc = 0 if sets_exist else 1
    binary = directory / "nft"
    binary.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "list" ] && [ "$2" = "set" ]; then\n'
        f"  exit {list_rc}\n"
        "fi\n"
        'if [ "$1" = "-f" ] && [ "$2" = "-" ]; then\n'
        f"  cat >'{batch_log}'\n"
        "  exit 0\n"
        "fi\n"
        "exit 1\n",
        encoding="utf-8",
    )
    binary.chmod(0o755)
    return binary, batch_log


def _env(config_dir: Path, **extra: str | Path) -> dict[str, str]:
    """Build an environment pointing relay helpers at ``config_dir``."""
    merged = dict(os.environ)
    merged["ORBYT_DERPER_CONFIG_DIR"] = str(config_dir)
    for key, value in extra.items():
        merged[key] = str(value)
    return merged


def _ucode_command() -> tuple[str, ...]:
    """Return ``ucode`` with native ``.so`` and ``MODULE_GLOB``."""
    found = shutil.which("ucode")
    if found is None:
        msg = "no ucode: run in the quality shell"
        raise LookupError(msg)
    binary = Path(found).resolve()
    native_glob = str(binary.parent.parent / "lib" / "ucode" / "*.so")
    return (str(binary), "-L", native_glob, "-L", MODULE_GLOB)


def _ucode_json(expression: str, env: Mapping[str, str] | None = None) -> Any:  # noqa: ANN401 # decoded JSON
    """Evaluate ``expression`` in ``ucode`` and decode JSON stdout."""
    output = process.run(*_ucode_command(), "-e", expression, env=env)
    return json.loads(output)


def _run_script(
    script: Path, *args: str, env: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    """Execute ``script`` under ``ucode`` with ``MODULE_GLOB``."""
    return process.result(*_ucode_command(), script, *args, env=env)


def _issue_cert(
    target_dir: Path,
    stem: str,
    san: str,
    *,
    days: int = 90,
    suffix: str = ".fullchain.crt",
) -> tuple[Path, Path]:
    """Generate an ECDSA P-384 certificate and key in ``target_dir``."""
    target_dir.mkdir(parents=True, exist_ok=True)
    crt = target_dir / f"{stem}{suffix}"
    key = target_dir / f"{stem}.key"
    process.run(
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-384",
        "-nodes",
        "-days",
        str(days),
        "-subj",
        f"/CN={stem}",
        "-addext",
        "extendedKeyUsage=serverAuth",
        "-addext",
        f"subjectAltName={san}",
        "-keyout",
        key,
        "-out",
        crt,
    )
    return crt, key


def _issue_expired_cert(
    work_dir: Path, target_dir: Path, stem: str, san: str
) -> tuple[Path, Path]:
    """Generate an expired ECDSA P-384 cert in ``target_dir``."""
    target_dir.mkdir(parents=True, exist_ok=True)
    crt = target_dir / f"{stem}.fullchain.crt"
    key = target_dir / f"{stem}.key"
    ca_dir = work_dir / f"ca-{stem}"
    ca_dir.mkdir(parents=True, exist_ok=True)
    (ca_dir / "index.txt").write_text("", encoding="utf-8")
    (ca_dir / "serial").write_text("01\n", encoding="utf-8")
    ca_cnf = ca_dir / "ca.cnf"
    ca_cnf.write_text(
        "[ca]\n"
        "default_ca = test_ca\n"
        "[test_ca]\n"
        f"dir = {ca_dir}\n"
        "database = $dir/index.txt\n"
        "new_certs_dir = $dir\n"
        "serial = $dir/serial\n"
        "default_md = sha256\n"
        "policy = policy_any\n"
        "x509_extensions = leaf_ext\n"
        "[policy_any]\n"
        "commonName = supplied\n"
        "[leaf_ext]\n"
        "extendedKeyUsage = serverAuth\n"
        f"subjectAltName = {san}\n",
        encoding="utf-8",
    )
    ca_crt = ca_dir / "ca.crt"
    ca_key = ca_dir / "ca.key"
    csr = ca_dir / "leaf.csr"
    process.run(
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-384",
        "-nodes",
        "-days",
        "365",
        "-subj",
        "/CN=Expired Test CA",
        "-keyout",
        ca_key,
        "-out",
        ca_crt,
    )
    process.run(
        "openssl",
        "req",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-384",
        "-nodes",
        "-subj",
        f"/CN={stem}",
        "-keyout",
        key,
        "-out",
        csr,
    )
    process.run(
        "openssl",
        "ca",
        "-batch",
        "-config",
        ca_cnf,
        "-cert",
        ca_crt,
        "-keyfile",
        ca_key,
        "-startdate",
        "20200101000000Z",
        "-enddate",
        "20210101000000Z",
        "-notext",
        "-in",
        csr,
        "-out",
        crt,
    )
    return crt, key


def _cert_sha256(cert_path: Path) -> str:
    """Return the lowercase SHA-256 DER digest of ``cert_path``."""
    output = process.run(
        "openssl", "x509", "-in", cert_path, "-noout", "-fingerprint", "-sha256"
    )
    _, digest = output.strip().split("=", 1)
    return digest.replace(":", "").lower()


def test_port_collisions_reject_reserved_router_and_einat_ports(
    tmp_path: Path,
) -> None:
    config_dir = _write_uci(tmp_path / "config")
    ts_bin = _fake_tailscale(tmp_path / "bin")
    env = _env(config_dir, ORBYT_TAILSCALE_BIN=ts_bin)

    result = _ucode_json(
        """
        import {
            reserved_ports, validate_derp, validate_relay
        } from 'tailscale.relay';
        let base = reserved_ports({
            exclude_derper: true, exclude_relay: true
        });
        let tcp_checks = {};
        for (let port in [ 22, 53, 80, 445, 20000, 25000, 29999 ])
            tcp_checks[`${port}`] = validate_derp({ enabled: true, port }, base);
        let udp_checks = {};
        for (let port in [ 53, 67, 546, 41641, 51820, 20000, 25000, 29999 ])
            udp_checks[`${port}`] = validate_relay(`${port}`, [], base);
        let free_derp = validate_derp(
            { enabled: true, port: 8443, stun_port: 3478 }, base
        );
        let eps = [ '198.51.100.2:41642', '[2001:db8::2]:41642' ];
        let free_relay = validate_relay('41642', eps, base);
        printf('%J\\n', { tcp_checks, udp_checks, free_derp, free_relay });
        """,
        env=env,
    )

    for port, checked in result["tcp_checks"].items():
        assert checked["ok"] is False, (port, checked)
        assert checked["field"] == "port", (port, checked)
    for port, checked in result["udp_checks"].items():
        assert checked["ok"] is False, (port, checked)
        assert checked["field"] == "relay_port", (port, checked)

    assert result["free_derp"]["ok"] is True
    assert result["free_relay"] == {
        "ok": True,
        "relay_port": "41642",
        "port": 41642,
        "relay_endpoints": ["198.51.100.2:41642", "[2001:db8::2]:41642"],
    }


def test_stun_and_peer_relay_reject_mutual_udp_collision(tmp_path: Path) -> None:
    config_dir = _write_uci(
        tmp_path / "config",
        {
            "derper": (
                "config derper 'config'\n"
                "\toption enabled '1'\n"
                "\toption port '8443'\n"
                "\toption stun '1'\n"
                "\toption stun_port '3478'\n"
                "\toption verify_clients '1'\n"
                "\toption region_id '900'\n"
                "\toption region_code 'orbyt'\n"
                "\toption region_name 'Orbyt'\n"
            )
        },
    )
    ts_bin = _fake_tailscale(tmp_path / "bin", relay_port=41642)
    env = _env(config_dir, ORBYT_TAILSCALE_BIN=ts_bin)

    result = _ucode_json(
        """
        import {
            effective_hostname, reserved_ports, validate_derp, validate_relay
        } from 'tailscale.relay';
        let relay_vs_stun = validate_relay(
            '3478', [], reserved_ports({ exclude_relay: true })
        );
        let stun_vs_relay = validate_derp(
            { enabled: true, port: 8443, stun: true, stun_port: 41642 },
            reserved_ports({ exclude_derper: true })
        );
        let stun_off_same_port = validate_derp(
            { enabled: true, port: 8443, stun: false, stun_port: 41642 },
            reserved_ports({ exclude_derper: true })
        );
        let disabled_colliding = validate_derp(
            { enabled: false, port: 25000, stun: true, stun_port: 41642 },
            reserved_ports({ exclude_derper: true })
        );
        let enabled_einat = validate_derp(
            { enabled: true, port: 25000, stun: true, stun_port: 3478 },
            reserved_ports({ exclude_derper: true })
        );
        let mixed_validate = validate_derp(
            { enabled: false, hostname: '  DERP.Example.COM  ' },
            reserved_ports({ exclude_derper: true })
        );
        let mixed_effective = effective_hostname('  DERP.Example.COM  ', 'ORBYT');
        printf('%J\\n', {
            relay_vs_stun,
            stun_vs_relay,
            stun_off_same_port,
            disabled_colliding,
            enabled_einat,
            mixed_validate,
            mixed_effective,
        });
        """,
        env=env,
    )

    assert result["relay_vs_stun"]["ok"] is False
    assert result["relay_vs_stun"]["field"] == "relay_port"
    assert "derper-stun" in result["relay_vs_stun"]["error"]

    assert result["stun_vs_relay"]["ok"] is False
    assert result["stun_vs_relay"]["field"] == "stun_port"
    assert "tailscale-relay" in result["stun_vs_relay"]["error"]

    assert result["stun_off_same_port"]["ok"] is True
    assert result["disabled_colliding"]["ok"] is True
    assert result["enabled_einat"]["ok"] is False
    assert result["enabled_einat"]["field"] == "port"
    assert result["mixed_validate"]["ok"] is True
    assert result["mixed_validate"]["config"]["hostname"] == "derp.example.com"
    assert result["mixed_effective"] == "derp.example.com"


def test_derp_and_relay_reject_invalid_fields(tmp_path: Path) -> None:
    config_dir = _write_uci(tmp_path / "config")
    env = _env(config_dir, ORBYT_TAILSCALE_BIN=_fake_tailscale(tmp_path / "bin"))

    result = _ucode_json(
        """
        import {
            reserved_ports, validate_derp, validate_relay
        } from 'tailscale.relay';
        let base = reserved_ports({
            exclude_derper: true, exclude_relay: true
        });
        printf('%J\\n', {
            low_region: validate_derp({ region_id: 899 }, base),
            high_region: validate_derp({ region_id: 65536 }, base),
            bad_code: validate_derp({ region_code: '-bad code' }, base),
            empty_name: validate_derp({ region_name: '   ' }, base),
            ctrl_name: validate_derp({ region_name: 'Orbyt\\nBad' }, base),
            ip_host: validate_derp({ hostname: '198.51.100.2' }, base),
            wild_host: validate_derp({ hostname: '*.example.com' }, base),
            under_host: validate_derp({ hostname: 'bad_host.example.com' }, base),
            bad_port: validate_relay('70000', [], base),
            dns_ep: validate_relay('41642', [ 'relay.example.com:41642' ], base),
            bare_ep: validate_relay('41642', [ '198.51.100.2' ], base),
            bad_v6_ep: validate_relay('41642', [ '[2001:db8::zz]:41642' ], base),
            cleared_relay: validate_relay('', [], base),
        });
        """,
        env=env,
    )

    expected_fields = {
        "low_region": "region_id",
        "high_region": "region_id",
        "bad_code": "region_code",
        "empty_name": "region_name",
        "ctrl_name": "region_name",
        "ip_host": "hostname",
        "wild_host": "hostname",
        "under_host": "hostname",
        "bad_port": "relay_port",
        "dns_ep": "relay_endpoints",
        "bare_ep": "relay_endpoints",
        "bad_v6_ep": "relay_endpoints",
    }
    for case, field in expected_fields.items():
        assert result[case]["ok"] is False, (case, result[case])
        assert result[case]["field"] == field, (case, result[case])

    assert result["cleared_relay"] == {
        "ok": True,
        "relay_port": "",
        "port": None,
        "relay_endpoints": [],
    }


def test_prepare_generates_stable_self_signed_p384_cert_and_clamped_key(
    tmp_path: Path,
) -> None:
    config_dir = _write_uci(tmp_path / "config")
    acme_dir = tmp_path / "acme"
    selfsigned_dir = tmp_path / "derper" / "selfsigned"
    run_dir = tmp_path / "run"
    env = _env(
        config_dir,
        ORBYT_DERPER_ACME_DIR=acme_dir,
        ORBYT_DERPER_SELFSIGNED_DIR=selfsigned_dir,
        ORBYT_DERPER_RUN_DIR=run_dir,
        ORBYT_DERPER_NO_CHOWN="1",
        ORBYT_TAILSCALE_BIN=_fake_tailscale(tmp_path / "bin"),
    )

    first = _run_script(PREPARE, env=env)
    assert first.returncode == 0, first.stderr

    state_file = run_dir / "state.json"
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["mode"] == "self_signed"
    assert state["hostname"] == "orbyt-gw.derp.internal"
    assert state["configured_hostname"] == ""
    assert state["cert_name"] == f"sha256-raw:{state['sha256']}"
    assert len(state["sha256"]) == 64

    staged_crt = run_dir / "certs" / "orbyt-gw.derp.internal.crt"
    staged_key = run_dir / "certs" / "orbyt-gw.derp.internal.key"
    assert staged_crt.is_file()
    assert staged_key.is_file()
    assert staged_crt.stat().st_mode & 0o777 == 0o644
    assert staged_key.stat().st_mode & 0o777 == 0o640
    assert _cert_sha256(staged_crt) == state["sha256"]

    cert_text = process.run("openssl", "x509", "-in", staged_crt, "-noout", "-text")
    assert "ASN1 OID: secp384r1" in cert_text
    assert "DNS:orbyt-gw.derp.internal" in cert_text

    key_file = tmp_path / "derper" / "derper.key"
    assert key_file.stat().st_mode & 0o777 == 0o600
    key_payload = json.loads(key_file.read_text(encoding="utf-8"))
    privkey = str(key_payload["PrivateKey"])
    assert privkey.startswith("privkey:")
    raw_hex = privkey.removeprefix("privkey:")
    assert len(raw_hex) == 64
    b0 = int(raw_hex[:2], 16)
    b31 = int(raw_hex[62:64], 16)
    assert b0 & 0x07 == 0
    assert b31 & 0x80 == 0
    assert b31 & 0x40 == 0x40

    # A second run preserves the self-signed digest and derper.key.
    second = _run_script(PREPARE, env=env)
    assert second.returncode == 0, second.stderr
    state_again = json.loads(state_file.read_text(encoding="utf-8"))
    assert state_again["sha256"] == state["sha256"]
    assert state_again["cert_name"] == state["cert_name"]
    assert json.loads(key_file.read_text(encoding="utf-8")) == key_payload


def test_prepare_prefers_exact_and_wildcard_acme_certificates(
    tmp_path: Path,
) -> None:
    config_dir = _write_uci(
        tmp_path / "config",
        {
            "derper": (
                "config derper 'config'\n"
                "\toption enabled '1'\n"
                "\toption hostname 'derp.example.com'\n"
                "\toption port '8443'\n"
                "\toption stun '1'\n"
                "\toption stun_port '3478'\n"
                "\toption verify_clients '1'\n"
                "\toption region_id '900'\n"
                "\toption region_code 'orbyt'\n"
                "\toption region_name 'Orbyt'\n"
            )
        },
    )
    acme_dir = tmp_path / "acme"
    selfsigned_dir = tmp_path / "derper" / "selfsigned"
    run_dir = tmp_path / "run"
    env = _env(
        config_dir,
        ORBYT_DERPER_ACME_DIR=acme_dir,
        ORBYT_DERPER_SELFSIGNED_DIR=selfsigned_dir,
        ORBYT_DERPER_RUN_DIR=run_dir,
        ORBYT_DERPER_NO_CHOWN="1",
        ORBYT_TAILSCALE_BIN=_fake_tailscale(tmp_path / "bin"),
    )

    exact_crt, exact_key = _issue_cert(
        acme_dir, "derp.example.com", "DNS:derp.example.com"
    )
    exact_sha = _cert_sha256(exact_crt)

    prepared = _run_script(PREPARE, env=env)
    assert prepared.returncode == 0, prepared.stderr
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert state["mode"] == "acme"
    assert not state["cert_name"]
    assert state["sha256"] == exact_sha
    assert (run_dir / "certs" / "derp.example.com.crt").read_text(
        encoding="utf-8"
    ) == exact_crt.read_text(encoding="utf-8")

    # Remove the exact cert and verify single-label *.example.com match.
    exact_crt.unlink()
    exact_key.unlink()
    wild_crt, _ = _issue_cert(acme_dir, "wildcard.example.com", "DNS:*.example.com")
    wild_sha = _cert_sha256(wild_crt)

    prepared_wild = _run_script(PREPARE, env=env)
    assert prepared_wild.returncode == 0, prepared_wild.stderr
    wild_state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert wild_state["mode"] == "acme"
    assert not wild_state["cert_name"]
    assert wild_state["sha256"] == wild_sha

    # Multi-label deep.sub.example.com must not match *.example.com.
    _write_uci(
        config_dir,
        {
            "derper": (
                "config derper 'config'\n"
                "\toption enabled '1'\n"
                "\toption hostname 'deep.sub.example.com'\n"
                "\toption port '8443'\n"
            )
        },
    )
    prepared_deep = _run_script(PREPARE, env=env)
    assert prepared_deep.returncode == 0, prepared_deep.stderr
    deep_state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert deep_state["mode"] == "self_signed"
    assert deep_state["cert_name"] == f"sha256-raw:{deep_state['sha256']}"
    # Stale staged certs are pruned from run_dir/certs.
    staged_names = sorted(path.name for path in (run_dir / "certs").iterdir())
    assert staged_names == ["deep.sub.example.com.crt", "deep.sub.example.com.key"]


def test_prepare_ignores_expired_or_mismatched_acme_and_renews_expiring_self_signed(
    tmp_path: Path,
) -> None:
    config_dir = _write_uci(
        tmp_path / "config",
        {
            "derper": (
                "config derper 'config'\n"
                "\toption enabled '1'\n"
                "\toption hostname 'derp.example.com'\n"
                "\toption port '8443'\n"
            )
        },
    )
    acme_dir = tmp_path / "acme"
    selfsigned_dir = tmp_path / "derper" / "selfsigned"
    run_dir = tmp_path / "run"
    env = _env(
        config_dir,
        ORBYT_DERPER_ACME_DIR=acme_dir,
        ORBYT_DERPER_SELFSIGNED_DIR=selfsigned_dir,
        ORBYT_DERPER_RUN_DIR=run_dir,
        ORBYT_DERPER_NO_CHOWN="1",
        ORBYT_TAILSCALE_BIN=_fake_tailscale(tmp_path / "bin"),
    )

    # Expired ACME certificate falls back to a fresh self-signed cert.
    expired_crt, expired_key = _issue_expired_cert(
        tmp_path, acme_dir, "derp.example.com", "DNS:derp.example.com"
    )
    expired_sha = _cert_sha256(expired_crt)

    res = _run_script(PREPARE, env=env)
    assert res.returncode == 0, res.stderr
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert state["mode"] == "self_signed"
    assert state["sha256"] != expired_sha

    # ACME certificate paired with a mismatched key is also rejected.
    expired_crt.unlink()
    expired_key.unlink()
    valid_crt, valid_key = _issue_cert(
        acme_dir, "derp.example.com", "DNS:derp.example.com"
    )
    _, other_key = _issue_cert(
        tmp_path / "other", "other.example.com", "DNS:other.example.com"
    )
    valid_key.write_text(other_key.read_text(encoding="utf-8"), encoding="utf-8")

    res_mismatch = _run_script(PREPARE, env=env)
    assert res_mismatch.returncode == 0, res_mismatch.stderr
    mismatch_state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert mismatch_state["mode"] == "self_signed"
    assert mismatch_state["sha256"] != _cert_sha256(valid_crt)

    # Self-signed certificate within 30 days of expiry is rotated.
    valid_crt.unlink()
    valid_key.unlink()
    short_crt, _ = _issue_cert(
        selfsigned_dir,
        "derp.example.com",
        "DNS:derp.example.com",
        days=10,
        suffix=".crt",
    )
    short_sha = _cert_sha256(short_crt)

    res_renewed = _run_script(PREPARE, env=env)
    assert res_renewed.returncode == 0, res_renewed.stderr
    renewed_state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert renewed_state["mode"] == "self_signed"
    assert renewed_state["sha256"] != short_sha


def test_build_snippets_formats_self_signed_and_acme_configs() -> None:
    sha = "a1" * 32
    result = _ucode_json(
        f"""
        import {{ build_snippets }} from 'tailscale.relay';
        let wan = {{ ipv4: '198.51.100.2', ipv6: '2001:db8::2' }};
        let v4_only = {{ ipv4: '198.51.100.2', ipv6: null }};
        let v6_only = {{ ipv4: null, ipv6: '2001:db8::2' }};
        let self_cfg = {{
            enabled: true,
            hostname: '',
            port: 8443,
            stun: true,
            stun_port: 3478,
            region_id: 900,
            region_code: 'orbyt',
            region_name: 'Orbyt',
        }};
        let self_state = {{
            mode: 'self_signed',
            hostname: 'orbyt-gw.derp.internal',
            configured_hostname: '',
            sha256: '{sha}',
        }};
        let acme_cfg = {{
            enabled: true,
            hostname: '  DERP.Example.COM  ',
            port: 443,
            stun: false,
            stun_port: 3478,
            region_id: 901,
            region_code: 'home',
            region_name: 'Home Relay',
        }};
        let acme_state = {{
            mode: 'acme',
            hostname: 'DERP.Example.COM',
            configured_hostname: 'DERP.Example.COM',
            sha256: '{sha}',
        }};
        let off = build_snippets({{ enabled: false }}, self_state, wan);
        printf('%J\\n', {{
            self_signed: build_snippets(self_cfg, self_state, wan),
            v4_only: build_snippets(self_cfg, self_state, v4_only),
            v6_only: build_snippets(self_cfg, self_state, v6_only),
            acme: build_snippets(acme_cfg, acme_state, wan),
            off,
        }});
        """
    )

    assert result["off"] is None

    self_json = json.loads(result["self_signed"]["tailscale"])
    self_region = self_json["derpMap"]["Regions"]["900"]
    assert self_region == {
        "RegionID": 900,
        "RegionCode": "orbyt",
        "RegionName": "Orbyt",
        "Nodes": [
            {
                "Name": "900a",
                "RegionID": 900,
                "HostName": "orbyt-gw.derp.internal",
                "IPv4": "198.51.100.2",
                "IPv6": "2001:db8::2",
                "STUNPort": 3478,
                "DERPPort": 8443,
                "CertName": f"sha256-raw:{sha}",
            }
        ],
    }
    self_yaml = yaml.safe_load(result["self_signed"]["headscale"])
    assert self_yaml == {
        "regions": {
            900: {
                "regionid": 900,
                "regioncode": "orbyt",
                "regionname": "Orbyt",
                "nodes": [
                    {
                        "name": "900a",
                        "regionid": 900,
                        "hostname": "orbyt-gw.derp.internal",
                        "ipv4": "198.51.100.2",
                        "ipv6": "2001:db8::2",
                        "stunport": 3478,
                        "derpport": 8443,
                        "certname": f"sha256-raw:{sha}",
                    }
                ],
            }
        }
    }

    v4_node = json.loads(result["v4_only"]["tailscale"])["derpMap"]["Regions"]["900"][
        "Nodes"
    ][0]
    assert (v4_node["IPv4"], v4_node["IPv6"]) == ("198.51.100.2", "none")
    v4_hs = yaml.safe_load(result["v4_only"]["headscale"])["regions"][900]["nodes"][0]
    assert (v4_hs["ipv4"], v4_hs["ipv6"]) == ("198.51.100.2", "none")

    v6_node = json.loads(result["v6_only"]["tailscale"])["derpMap"]["Regions"]["900"][
        "Nodes"
    ][0]
    assert (v6_node["IPv4"], v6_node["IPv6"]) == ("none", "2001:db8::2")
    v6_hs = yaml.safe_load(result["v6_only"]["headscale"])["regions"][900]["nodes"][0]
    assert (v6_hs["ipv4"], v6_hs["ipv6"]) == ("none", "2001:db8::2")

    acme_json = json.loads(result["acme"]["tailscale"])
    acme_node = acme_json["derpMap"]["Regions"]["901"]["Nodes"][0]
    assert acme_node == {
        "Name": "901a",
        "RegionID": 901,
        "HostName": "derp.example.com",
        "STUNPort": -1,
        "DERPPort": 443,
    }
    acme_yaml = yaml.safe_load(result["acme"]["headscale"])
    assert acme_yaml == {
        "regions": {
            901: {
                "regionid": 901,
                "regioncode": "home",
                "regionname": "Home Relay",
                "nodes": [
                    {
                        "name": "901a",
                        "regionid": 901,
                        "hostname": "derp.example.com",
                        "stunport": -1,
                        "derpport": 443,
                    }
                ],
            }
        }
    }


def test_firewall_reconciles_sets_atomically_and_handles_stopping_derper(
    tmp_path: Path,
) -> None:
    config_dir = _write_uci(
        tmp_path / "config",
        {
            "derper": (
                "config derper 'config'\n"
                "\toption enabled '1'\n"
                "\toption port '8443'\n"
                "\toption stun '1'\n"
                "\toption stun_port '3478'\n"
                "\toption verify_clients '1'\n"
                "\toption region_id '900'\n"
                "\toption region_code 'orbyt'\n"
                "\toption region_name 'Orbyt'\n"
            )
        },
    )
    ts_bin = _fake_tailscale(
        tmp_path / "bin", backend_state="Running", relay_port=41642
    )
    nft_bin, batch_log = _fake_nft(tmp_path / "bin")
    env = _env(config_dir, ORBYT_TAILSCALE_BIN=ts_bin, ORBYT_NFT_BIN=nft_bin)

    both = _run_script(FIREWALL, env=env)
    assert both.returncode == 0, both.stderr
    assert batch_log.read_text(encoding="utf-8") == (
        "flush set inet fw4 tailscale_relay_tcp\n"
        "flush set inet fw4 tailscale_relay_udp\n"
        "add element inet fw4 tailscale_relay_tcp { 8443 }\n"
        "add element inet fw4 tailscale_relay_udp { 3478, 41642 }\n"
    )

    # --stopping-derper drops DERP ports while retaining Peer Relay.
    stopping = _run_script(FIREWALL, "--stopping-derper", env=env)
    assert stopping.returncode == 0, stopping.stderr
    assert batch_log.read_text(encoding="utf-8") == (
        "flush set inet fw4 tailscale_relay_tcp\n"
        "flush set inet fw4 tailscale_relay_udp\n"
        "add element inet fw4 tailscale_relay_udp { 41642 }\n"
    )

    # Disconnected node with DERP stopped flushes both sets empty.
    ts_stopped = _fake_tailscale(
        tmp_path / "bin-stopped", backend_state="Stopped", relay_port=41642
    )
    stopped_env = _env(
        config_dir, ORBYT_TAILSCALE_BIN=ts_stopped, ORBYT_NFT_BIN=nft_bin
    )
    empty = _run_script(FIREWALL, "--stopping-derper", env=stopped_env)
    assert empty.returncode == 0, empty.stderr
    assert batch_log.read_text(encoding="utf-8") == (
        "flush set inet fw4 tailscale_relay_tcp\n"
        "flush set inet fw4 tailscale_relay_udp\n"
    )

    # When fw4 sets are not loaded yet, exit 0 without writing a batch.
    nft_absent, absent_log = _fake_nft(tmp_path / "bin-absent", sets_exist=False)
    absent = _run_script(
        FIREWALL,
        env=_env(config_dir, ORBYT_TAILSCALE_BIN=ts_bin, ORBYT_NFT_BIN=nft_absent),
    )
    assert absent.returncode == 0, absent.stderr
    assert not absent_log.exists()


def test_firewall_include_and_uci_defaults_are_valid_posix_shell() -> None:
    assert FIREWALL_INCLUDE.is_file()
    assert UCI_DEFAULTS.is_file()
    assert FIREWALL_INCLUDE.stat().st_mode & 0o777 == 0o644
    assert UCI_DEFAULTS.stat().st_mode & 0o777 == 0o755

    for script in (FIREWALL_INCLUDE, UCI_DEFAULTS):
        checked = process.result("sh", "-n", script)
        assert checked.returncode == 0, (script, checked.stderr)

    include_text = FIREWALL_INCLUDE.read_text(encoding="utf-8")
    assert "/usr/libexec/orbyt-tailscale-firewall" in include_text

    defaults_text = UCI_DEFAULTS.read_text(encoding="utf-8")
    assert "set firewall.tailscale_relay=include" in defaults_text
    assert "set firewall.tailscale_relay.type='script'" in defaults_text
    assert (
        "set firewall.tailscale_relay.path='/usr/share/orbyt-derper/firewall.include'"
        in defaults_text
    )
    assert "set firewall.tailscale_relay.fw4_compatible='1'" in defaults_text
    assert "commit firewall" in defaults_text
