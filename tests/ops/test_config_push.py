"""ops/config-push: the private configuration, encrypted and pushed.

The module's router got all of it once (``pushed``); each test pushes
what it changed and discards it after. test_config_push_failure.py has
the pushes that fail.
"""

import json
import re
import shlex
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.arguments import COMMAND_LINES, recorded
from orbyt_tests.device.paths import ROOT_ALONE, scratch
from orbyt_tests.device.trust import trust_ca
from orbyt_tests.model import git, process
from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.isp import LOGIN
from orbyt_tests.services import certs, ddns, tunnel
from orbyt_tests.services.config import TIME_ZONE, ConfigRepository
from orbyt_tests.services.proxy import (
    BACKEND,
    BACKENDS,
    PROXY_MODEL,
    PROXY_MODEL_DIR,
    wait_proxy,
)
from orbyt_tests.services.pushed import PROXY_FILE, SHARE_USER, UPLOAD, Pushed
from orbyt_tests.services.vpn import preauth_key, wait_running

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

    from orbyt_tests.device.router import Router

CAPABILITY = "ops/config-push"
# A share user a later push adds, so that it writes the SMB users again.
ADDED_SHARE_USER = frozendict({"name": "added", "password": "added-secret-2"})
SERVICES = ("dropbear", "network", "proxy", "qosify", "smb", "system", "tailscale")
# A password gitleaks' generic rule surely catches in plain text. A
# random one now and then falls short of its entropy threshold, or holds
# one of its stop words.
PLAIN_SECRET = "vZ8qK3wT9mX2pL7nR4cB"  # gitleaks:allow (only scanned for)
# Where the router records, while a push runs, the modes of its copy of
# the push and the command lines of its processes.
MODES = scratch("push-modes")
COMMANDS = scratch("push-commands")
# A fifth of a second: the router's BusyBox sleep takes whole seconds
# only, and fails at once on a fraction.
PAUSE = "ucode -e 'sleep(200)'"
WATCH = (
    f"while :; do ls -ldn {UPLOAD} 2>/dev/null;"
    f" ls -lnR {UPLOAD}/new 2>/dev/null; {PAUSE};"
    f" done >{MODES} & while :; do {COMMAND_LINES}; {PAUSE}; done >{COMMANDS}"
)
# Modes of a file and of a directory that root alone can read.
ROOT_ONLY = (ROOT_ALONE[0], "drwx------")
# The tailscale CLI and ksmbd.adduser, links to the binaries that act by
# the name they run under, and where the arguments of their runs are
# recorded.
TAILSCALE = "/usr/sbin/tailscale"
TAILSCALE_ARGUMENTS = scratch("tailscale-arguments")
ADDUSER = "/usr/sbin/ksmbd.adduser"
ADDUSER_ARGUMENTS = scratch("adduser-arguments")
# Where a push keeps Tailscale's auth key until its login.
TAILSCALE_KEY = "/etc/orbyt-config/tailscale.key"
# config-push's line for a service it pushed.
PUSHED_LINE = re.compile(r"^==> (\S+): pushed$", re.MULTILINE)
# A daemon that ends three seconds after it starts, which procd starts
# again a second later, for ever (respawn: threshold, timeout, retries,
# none meaning no limit).
FLAPPING = "orbyt-test-flapping"
FLAPPING_INSTANCE = frozendict(
    {
        "command": ["/bin/sh", "-c", "sleep 3"],
        "respawn": ["3600", "1", "0"],
    }
)


def _pwddb_entry(router: Router, database: str, user: str) -> str:
    """Return ``user``'s line in the ksmbd password ``database``."""
    return router.run(f"grep '^{user}:' {database}")


def _assert_unchanged(result: subprocess.CompletedProcess[str]) -> None:
    """Assert that the push found every service unchanged."""
    assert result.returncode == 0, result.stderr
    for service in SERVICES:
        assert f"{service}: unchanged" in result.stderr


@spec(CAPABILITY, "Secrets committed encrypted", "Scan the private repository")
def test_no_secret_in_the_history(pushed: Pushed, tmp_path: Path) -> None:
    def leaks(directory: Path) -> str | None:
        """Return gitleaks' findings in ``directory``, or None.

        It scans the repository's history.
        """
        report = tmp_path / f"{directory.name}.json"
        scan = process.result(
            "gitleaks", "git", "--no-banner", "--report-path", report, directory
        )
        return (
            None
            if scan.returncode == 0
            else report.read_text(encoding="utf-8") + scan.stderr
        )

    repository = pushed.repository
    assert leaks(repository.directory) is None
    # The scanner does find a secret that went in plain, forced past the
    # .gitignore, which keeps out every file it does not name.
    plain = ConfigRepository(tmp_path / "plain", repository.age_key)
    git.run(tmp_path, "clone", "-q", str(repository.directory), str(plain.directory))
    (plain.directory / "secrets" / "pppoe.yaml").write_text(
        f"password: '{PLAIN_SECRET}'\n", encoding="utf-8"
    )
    git.run(plain.directory, "add", "--force", "secrets/pppoe.yaml")
    plain.commit("a secret in plain text")
    assert leaks(plain.directory) is not None


@spec(CAPABILITY, "Repeatable push results", "Repeated push")
def test_a_repeated_push_restarts_nothing(pushed: Pushed) -> None:
    before = pushed.state()
    _assert_unchanged(pushed.push())
    assert pushed.state() == before


@spec(CAPABILITY, "The network and the proxy pushed first", "A push of every service")
def test_the_network_and_the_proxy_are_pushed_first(pushed: Pushed) -> None:
    order = PUSHED_LINE.findall(pushed.first)
    assert order[:2] == ["network", "proxy"], order
    assert order[2:] == sorted(order[2:]), order
    # The WAN was up for the services after them: the certificate the
    # fixture waited for among them.
    assert "the WAN is not up" not in pushed.first, pushed.first


@spec(CAPABILITY, "SSH key authentication only", "A push that restarts the SSH server")
def test_a_push_that_restarts_ssh_keeps_the_sessions(pushed: Pushed) -> None:
    router, repository = pushed.router, pushed.repository
    template = repository.template("dropbear")
    skeleton = template.read_text(encoding="utf-8")
    listener = router.pids("dropbear")
    with router.session() as session:
        # A setting on dropbear's command line: procd restarts it.
        template.write_text(
            f"{skeleton}set dropbear.@dropbear[0].MaxAuthTries='4'\n", encoding="utf-8"
        )
        repository.commit("SSH: four tries")
        try:
            result = pushed.push()
        finally:
            template.write_text(skeleton, encoding="utf-8")
            repository.commit("SSH as the skeleton has it")
        assert result.returncode == 0, result.stderr
        assert "dropbear: pushed" in result.stderr
        # Every service after dropbear's was pushed in the same push.
        assert result.stderr.rstrip().endswith(f"pushed to {router.address}")
        assert router.pids("dropbear") != listener
        assert session.answers()
    restored = pushed.push()
    assert restored.returncode == 0, restored.stderr


@spec(
    CAPABILITY, "Validate before changing the device", "A configuration that validates"
)
def test_a_push_leaves_no_change_uncommitted(pushed: Pushed) -> None:
    router = pushed.router
    key = shlex.quote(pushed.wireguard_key)
    # The WireGuard key, changed on the router since the push: the
    # network batch changes it again, though the push's files are as
    # they were. uci records no change for a value an option already
    # holds.
    router.run(
        "uci set network.wg0.private_key=changed-on-the-router && uci commit network"
    )
    try:
        _assert_unchanged(pushed.push())
        assert router.run("uci changes") == ""
        # No file of uci's change directory holds a secret of the push.
        assert router.returncode(f"grep -rqF -- {key} /tmp/.uci") != 0
    finally:
        router.run(f"uci set network.wg0.private_key={key} && uci commit network")


@spec(
    CAPABILITY,
    "A push commits only its own changes",
    "Uncommitted change to another package",
)
def test_an_uncommitted_change_to_another_package_stays(pushed: Pushed) -> None:
    router = pushed.router
    committed = router.run("sha256sum /etc/config/system")
    router.run("uci set system.@system[0].description=uncommitted")
    # A changed batch, of uhttpd's configuration, that sets uhttpd's
    # home to what it is.
    home = router.run("uci get uhttpd.main.home")
    template = pushed.repository.template("uhttpd")
    template.write_text(f"set uhttpd.main.home='{home}'\n", encoding="utf-8")
    try:
        result = pushed.push()
        assert result.returncode == 0, result.stderr
        assert "uhttpd: pushed" in result.stderr, result.stderr
        changes = router.run("uci changes").splitlines()
        assert len(changes) == 1, changes
        assert changes[0].startswith("system."), changes
        assert changes[0].endswith(".description='uncommitted'"), changes
        assert router.run("sha256sum /etc/config/system") == committed
    finally:
        pushed.repository.discard()
        router.run("uci revert system")


@spec(CAPABILITY, "Secrets on the device for root alone", "Secrets on the device")
def test_secrets_on_the_device_are_root_s(pushed: Pushed) -> None:
    router = pushed.router
    auth_key = preauth_key(pushed.online.network)
    account = pushed.online.network.layout.cloudflare
    # Another share user too: the push writes the SMB users again. And
    # another Cloudflare token, with the certificate's state gone: the
    # push starts the dynamic DNS services anew and the certificate's
    # issuance from nothing, both with the token. And another tunnel
    # token, which the push replaces the connector for.
    token = ddns.OTHER_TOKEN
    connector = tunnel.connector(router)
    pushed.repository.write_secrets(
        pushed.secrets(
            auth_key,
            share_users=(SHARE_USER, ADDED_SHARE_USER),
            token=token,
            tunnel_token=tunnel.OTHER_TOKEN,
        )
    )
    cloudflare.set_token(account, token)
    cloudflare.forget(account)
    router.run(f"rm -rf {certs.STATE}")
    router.detach(WATCH)
    try:
        with (
            recorded(router, TAILSCALE, TAILSCALE_ARGUMENTS),
            recorded(router, ADDUSER, ADDUSER_ARGUMENTS),
        ):
            result = pushed.push()
            # The issuance outlasts the push, sampled to its end.
            pushed.wait_issued()
            replaced = tunnel.replaced(router, connector)
    finally:
        router.run(f"pkill -f '{MODES}' || true; pkill -f '{COMMANDS}' || true")
        pushed.repository.commit("another tailnet key and share user")
    assert result.returncode == 0, result.stderr
    # The entries of the listings: a file's line starts with "-", a
    # directory's with "d".
    modes = [
        line.split()[0]
        for line in router.run(f"cat {MODES}").splitlines()
        if line[:1] in {"-", "d"}
    ]
    assert modes
    assert set(modes) <= set(ROOT_ONLY), modes
    assert router.returncode(f"[ -e {UPLOAD} ]") != 0
    # No one else could have made the copy's directory, or a link by its
    # name, before the push did: its parent is root's, and neither its
    # group nor others write to it.
    mode, _, owner = router.run("ls -ldn /var/run/").split()[:3]
    assert (owner, mode[5], mode[8]) == ("0", "-", "-"), (mode, owner)
    files = router.run(f"ls {PROXY_MODEL_DIR}/* {BACKEND.rendered}").split()
    assert {router.listed(file)[0] for file in files} == {ROOT_ONLY[0]}
    # The model's directory, and each backend's that its configuration
    # is rendered into.
    rendered = [backend.rendered.rpartition("/")[0] for backend in BACKENDS.values()]
    for directory in (PROXY_MODEL_DIR, *rendered):
        assert router.run(f"ls -ldn {directory}").split()[0] == ROOT_ONLY[1]
    # Tailscale's key served its login, which tailscaled keeps: it went.
    assert router.returncode(f"[ -e {TAILSCALE_KEY} ]") != 0
    # The key reaches tailscale in its file, and no command line sampled
    # holds it.
    assert "--auth-key=file:" in router.run(f"cat {TAILSCALE_ARGUMENTS}")
    assert auth_key not in router.run(f"cat {TAILSCALE_ARGUMENTS} {COMMANDS}")
    # The Cloudflare token is in the dynamic DNS services' and the
    # certificate's configuration, root's alone, and on no command line
    # sampled, while the services updated their records and the
    # certificate was issued with it.
    for config in (ddns.CONFIG, certs.CONFIG):
        assert router.listed(config)[0] == ROOT_ONLY[0]
        assert token in router.run(f"cat {config}")
    asked = cloudflare.requests(account)
    # The challenge's record was made with the new token: the issuance
    # ran while the command lines were sampled.
    assert ("POST", token) in {(request.method, request.token) for request in asked}
    assert token not in router.run(f"cat {COMMANDS}")
    # The tunnel's token is in its configuration, root's alone, and in
    # the environment of the connector the push started, on no command
    # line sampled.
    assert router.listed(tunnel.CONFIG)[0] == ROOT_ONLY[0]
    held = tunnel.environment(router, replaced)[tunnel.TOKEN_VARIABLE]
    assert held == tunnel.OTHER_TOKEN
    assert tunnel.OTHER_TOKEN not in router.run(f"cat {COMMANDS}")
    # A share user's password reaches ksmbd.adduser on its standard
    # input, never on a command line, and is the one it stores when
    # given it as -p's argument.
    added, password = ADDED_SHARE_USER["name"], ADDED_SHARE_USER["password"]
    assert added in router.run(f"cat {ADDUSER_ARGUMENTS}").split()
    assert password not in router.run(f"cat {ADDUSER_ARGUMENTS} {COMMANDS}")
    reference = scratch("orbyt-test-pwddb")
    router.run(
        f": >{reference} && ksmbd.adduser -P {reference}"
        f" -p {shlex.quote(password)} {added} >&2"
    )
    entry = _pwddb_entry(router, "/etc/ksmbd/ksmbdpwd.db", added)
    assert entry == _pwddb_entry(router, reference, added), entry


@spec(CAPABILITY, "Every reloaded service checked", "A daemon that restarts by itself")
def test_a_daemon_restarting_by_itself_fails_no_push(pushed: Pushed) -> None:
    router, repository = pushed.router, pushed.repository
    service = {"name": FLAPPING, "instances": {"flapping": FLAPPING_INSTANCE}}
    router.run(f"ubus call service set {shlex.quote(json.dumps(service))}")
    # The proxy's push restarts it, and waits until every other daemon
    # ran on unrestarted: the flapping one never does.
    repository.write_proxy(PROXY_FILE, f"{PROXY_MODEL}# Pushed again.\n")
    try:
        result = pushed.push()
    finally:
        router.run(f'ubus call service delete \'{{"name": "{FLAPPING}"}}\'')
        repository.discard()
        restored = pushed.push()
    assert result.returncode == 0, result.stderr
    assert "proxy: pushed" in result.stderr, result.stderr
    assert f"{FLAPPING}/flapping: restarting by themselves" in result.stderr, (
        result.stderr
    )
    assert restored.returncode == 0, restored.stderr


@spec(
    CAPABILITY,
    "Configuration persists across A/B upgrades",
    "Upgrade to the other slot",
)
def test_the_configuration_survives_an_upgrade(
    pushed: Pushed, upgrade_image: Path
) -> None:
    router = pushed.router
    wait_running(router)
    tailnet_address = router.run("tailscale ip -4")
    router.upgrade(upgrade_image)
    pushed.online.reconnected()
    # The sandbox's CA is no configuration of the router's, and the
    # upgrade kept none of it: it comes again, and tailscaled, which
    # reads it once, anew.
    trust_ca(router, pushed.online.network.layout.pki)
    router.run("/etc/init.d/tailscale restart")
    user, password = LOGIN
    assert router.run("uci get network.wan.username") == user
    assert router.run("uci get network.wan.password") == password
    assert router.run("uci get network.wg0.private_key") == pushed.wireguard_key
    zone, offset = TIME_ZONE
    assert router.run("uci get system.@system[0].zonename") == zone
    assert router.run("date +%z") == offset
    assert router.run("uci get dropbear.@dropbear[0].PasswordAuth") == "off"
    assert pushed.has_test_model()
    assert router.returncode(f"{BACKEND.service} enabled") == 0
    wait_proxy(router)
    wait_running(router)
    assert router.run("tailscale ip -4") == tailnet_address
    assert (
        router.returncode(f"grep -q '^{SHARE_USER['name']}:' /etc/ksmbd/ksmbdpwd.db")
        == 0
    )
    # The new slot knows what was pushed, and keeps the router's host
    # key: pushing again, to the key pinned before, changes nothing.
    _assert_unchanged(pushed.push(trust=False))
