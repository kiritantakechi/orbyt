"""ops/config-push: the private configuration, encrypted and pushed.

The module's private repository is config-init's, filled in as an
administrator fills it: the ISP account, WireGuard's key, the tailnet
login (a preauth key of the emulated internet's headscale) and a share
user in the encrypted secrets, the proxy's test model encrypted beside
them. It is pushed once to the module's router, online and
trusting the emulated internet, over SSH with the harness's key; each
test pushes what it changed and discards it after.
"""

import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.arguments import COMMAND_LINES, recorded
from orbyt_tests.device.paths import ROOT_ALONE, scratch
from orbyt_tests.device.trust import trust_ca
from orbyt_tests.model import git, process
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.sandbox import cloudflare, cloudflare_edge
from orbyt_tests.sandbox.isp import LOGIN
from orbyt_tests.services import certs, ddns, tunnel
from orbyt_tests.services.config import TIME_ZONE, ConfigRepository
from orbyt_tests.services.datapath import (
    BACKENDS,
    HONK,
    NATIVE_API,
    NATIVE_API_TOKEN,
    PROXY_MODEL,
    PROXY_MODEL_DIR,
    PROXY_MODEL_FILE,
    wait_proxy,
)
from orbyt_tests.services.vpn import HEADSCALE_URL, clear, key_pair, preauth_key

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator, Mapping
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.services.datapath import Online

CAPABILITY = "ops/config-push"
SHARE_USER = frozendict({"name": "pushed", "password": "pushed-secret-1"})
# A share user a later push adds, so that it writes the SMB users again.
ADDED_SHARE_USER = frozendict({"name": "added", "password": "added-secret-2"})
# An address the LAN cannot come up with (netifd: INVALID_ADDRESS).
BAD_LAN_ADDRESS = "10.0.0.300/24"
# The requirement on honk's settings that the firmware sets: the model
# has no key for them, and refuses one it does not know.
FIRMWARE_SETTINGS = "Proxy user config cannot set the firmware's settings"
# The file of the proxy's model the tests push: it replaces the
# skeleton's template, of the same name.
PROXY_FILE = "proxy"
SERVICES = ("dropbear", "network", "proxy", "qosify", "smb", "system", "tailscale")
# The processes the services' reloads restart: honk's, the WAN's pppd,
# the SMB server's and tailscaled.
RESTARTED = ("honk-core", "pppd", "ksmbd.mountd", "tailscaled")
ROOT_PASSWORD = "not-for-config-push"
# A password gitleaks' generic rule surely catches in plain text. A
# random one now and then falls short of its entropy threshold, or holds
# one of its stop words.
PLAIN_SECRET = "vZ8qK3wT9mX2pL7nR4cB"  # gitleaks:allow (only scanned for)
TAILSCALE_TIMEOUT = 180
# The router's copy of a push, in a directory where root alone makes
# entries; where the router records, while a push runs, the modes of the
# copy and the command lines of its processes.
UPLOAD = "/var/run/orbyt-push"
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
# Where a push keeps Tailscale's auth key until its login.
TAILSCALE_KEY = "/etc/orbyt-config/tailscale.key"
TAILSCALE_ARGUMENTS = scratch("tailscale-arguments")
ADDUSER = "/usr/sbin/ksmbd.adduser"
ADDUSER_ARGUMENTS = scratch("adduser-arguments")
# An auth key headscale refuses: any it did not issue. Not shaped like
# Tailscale's own keys, which secret scanners look for.
REFUSED_KEY = "orbyt-test-refused-key"
# A docroot uhttpd refuses to start with.
NO_DOCROOT = "/nonexistent"
# A command procd runs ahead of uhttpd's reload, for longer than a
# daemon may take to restart: procd runs its trigger commands one at a
# time.
AHEAD = "orbyt-test-ahead"
AHEAD_SECONDS = 30
# A group a rule of the model routes to and no group of it declares.
MISSING_GROUP = "no-such-group"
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


@dataclass(frozen=True, slots=True)
class Pushed:
    """The module's repository and secrets, pushed to its router."""

    online: Online
    repository: ConfigRepository
    identity: Path
    wireguard_key: str
    # What the first push, of every service, said on standard error.
    first: str = ""

    @property
    def router(self) -> Router:
        """The router pushed to."""
        return self.online.router

    def push(self) -> subprocess.CompletedProcess[str]:
        """Push the repository as it is now."""
        return self.repository.push(self.router.address, self.identity)


def _state(router: Router) -> dict[str, str]:
    """Return what a push changes on the router.

    That includes the processes a reload restarts.
    """
    return {
        "pushed": router.run(
            "cat /etc/orbyt-config/* /etc/orbyt-proxy/* /etc/honk/* | sha256sum"
        ),
        "uci": router.run("uci export | sha256sum"),
        **{name: router.run(f"pidof {name} || true") for name in RESTARTED},
    }


def _secrets(
    pushed: Pushed,
    auth_key: str,
    share_users: tuple[Mapping[str, str], ...] = (SHARE_USER,),
    token: str = ddns.TOKEN,
    tunnel_token: str = tunnel.TOKEN,
) -> dict[str, object]:
    """Return the secrets, these four among them."""
    user, password = LOGIN
    return {
        "pppoe": {"username": user, "password": password},
        "wireguard": {"private_key": pushed.wireguard_key},
        "tailscale": {"auth_key": auth_key, "login_server": HEADSCALE_URL},
        "smb": {"users": list(share_users)},
        "cloudflare": {"api_token": token, "tunnel_token": tunnel_token},
    }


def _wait_issued(router: Router) -> None:
    """Wait until the pushed certificate is issued and linked."""
    until(
        lambda: certs.is_issued(router),
        timeout=certs.ISSUE_TIMEOUT,
        what="pushed certificate issued",
        notes=lambda: [router.log(certs.SERVICE)],
    )


def _pwddb_entry(router: Router, database: str, user: str) -> str:
    """Return ``user``'s line in the ksmbd password ``database``."""
    return router.run(f"grep '^{user}:' {database}")


def _assert_put_back(result: subprocess.CompletedProcess[str], name: str) -> None:
    """Assert that the push failed and ``name`` was put back.

    It says that ``name``'s previous configuration is back.
    """
    assert result.returncode != 0, result.stderr
    assert f"{name} did not come back with the new configuration" in result.stderr, (
        result.stderr
    )
    assert "the previous one is back" in result.stderr, result.stderr


def _refused(pushed: Pushed, model: str) -> subprocess.CompletedProcess[str]:
    """Push the proxy's model as ``model``; assert it is refused.

    The push must fail and change nothing.
    """
    router = pushed.router
    before = _state(router)
    pushed.repository.write_proxy(PROXY_FILE, model)
    try:
        result = pushed.push()
    finally:
        pushed.repository.discard()
    assert result.returncode != 0, result.stderr
    assert _state(router) == before
    return result


def _proxy_model_sha256(router: Router) -> str:
    return router.run(f"sha256sum {PROXY_MODEL_FILE} | cut -d' ' -f1")


@pytest.fixture(scope="module")
def pushed(
    trusted_ca: Online, harness_key: Path, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Pushed]:
    """Fill in the repository and push it once.

    Wait until the tailnet has the router.
    """
    online = trusted_ca
    network = online.network
    clear(network)
    # tailscaled loads the trusted CAs once: after the test CA came.
    online.router.run("/etc/init.d/tailscale restart")
    repository = ConfigRepository.create(tmp_path_factory.mktemp("config"))
    user, password = LOGIN
    private, _ = key_pair()
    repository.write_secrets(
        {
            "pppoe": {"username": user, "password": password},
            "wireguard": {"private_key": private},
            "tailscale": {
                "auth_key": preauth_key(network),
                "login_server": HEADSCALE_URL,
            },
            "smb": {"users": [SHARE_USER]},
            "cloudflare": {
                "api_token": ddns.TOKEN,
                "tunnel_token": tunnel.TOKEN,
            },
        }
    )
    # The skeleton's dynamic DNS services and certificate, named and on,
    # for the stand-in's account, and its tunnel, on.
    cloudflare.write(network.layout.cloudflare, ddns.account())
    for config, named in (
        ("ddns", ddns.named),
        ("acme", certs.named),
        (tunnel.SERVICE, tunnel.named),
    ):
        template = repository.template(config)
        template.write_text(
            named(template.read_text(encoding="utf-8")), encoding="utf-8"
        )
    repository.write_proxy(PROXY_FILE, PROXY_MODEL)
    repository.commit("the router's configuration")
    result = Pushed(online, repository, harness_key, private)
    first = result.push()
    if first.returncode != 0:
        pytest.fail(f"the first push failed: {first.stderr}")
    # The push does not wait for the certificate; the tests start once
    # its issuance is over.
    _wait_issued(online.router)
    yield replace(result, first=first.stderr)
    clear(network)
    cloudflare_edge.forget(network.layout.cloudflare_edge)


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


@spec(
    CAPABILITY,
    "Validate before changing the device",
    "Syntax error in the proxy config",
)
def test_a_proxy_syntax_error_changes_nothing(pushed: Pushed) -> None:
    result = _refused(pushed, PROXY_MODEL.replace("[route]", "[route", 1))
    assert f"{PROXY_FILE}.toml is no part of a model" in result.stderr
    assert "TOML parse error" in result.stderr
    assert "is unchanged" in result.stderr
    assert pushed.router.returncode(f"test -e {UPLOAD}") != 0


@spec(
    CAPABILITY,
    "Validate before changing the device",
    "Configuration the proxy would refuse",
)
def test_a_model_the_engine_refuses_changes_nothing(pushed: Pushed) -> None:
    # It parses, and routes to a group the model does not declare.
    model = PROXY_MODEL.replace('to = "proxy"', f'to = "{MISSING_GROUP}"', 1)
    result = _refused(pushed, model)
    assert f'"{MISSING_GROUP}" is no group, direct or block' in result.stderr
    assert "the model does not render for honk" in result.stderr


@spec(CAPABILITY, "Repeatable push results", "Repeated push")
def test_a_repeated_push_restarts_nothing(pushed: Pushed) -> None:
    router = pushed.router
    before = _state(router)
    result = pushed.push()
    assert result.returncode == 0, result.stderr
    for service in SERVICES:
        assert f"{service}: unchanged" in result.stderr
    assert _state(router) == before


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
        result = pushed.push()
        assert result.returncode == 0, result.stderr
        for service in SERVICES:
            assert f"{service}: unchanged" in result.stderr
        assert router.run("uci changes") == ""
        # No file of uci's change directory holds a secret of the push.
        assert router.returncode(f"grep -rqF -- {key} /tmp/.uci") != 0
    finally:
        router.run(f"uci set network.wg0.private_key={key} && uci commit network")


@spec(
    CAPABILITY,
    "A push commits only its own changes",
    "Uncommitted change to a pushed package",
)
def test_a_push_beside_an_uncommitted_change_to_its_package_is_refused(
    pushed: Pushed,
) -> None:
    router = pushed.router
    key = shlex.quote(pushed.wireguard_key)
    # The WireGuard key, changed on the router since the push, for the
    # network batch to change network; and an uncommitted change to it,
    # as LuCI holds a change until it is saved.
    router.run(
        "uci set network.wg0.private_key=changed-on-the-router && uci commit network"
        " && uci set network.wan.mtu=1400"
    )
    try:
        before = _state(router)
        result = pushed.push()
        assert result.returncode != 0, result.stderr
        assert "uncommitted changes to network" in result.stderr, result.stderr
        assert "is unchanged" in result.stderr, result.stderr
        assert _state(router) == before
        assert "network.wan.mtu='1400'" in router.run("uci changes network")
    finally:
        router.run(
            f"uci revert network && uci set network.wg0.private_key={key}"
            " && uci commit network"
        )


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
    template = pushed.repository.directory / "uci" / "uhttpd.uci.tmpl"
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


@spec(CAPABILITY, "A failed service's configuration restored", "Service reload fails")
def test_a_service_that_fails_is_put_back(pushed: Pushed) -> None:
    router = pushed.router
    before = (
        router.run("uci get network.lan.ipaddr"),
        router.run("cat /etc/orbyt-config/network"),
    )
    # A batch uci takes but the LAN cannot come up with: without the
    # rollback, the router would be out of reach from the LAN.
    template = pushed.repository.directory / "uci" / "network.uci.tmpl"
    batch = template.read_text(encoding="utf-8")
    template.write_text(
        f"{batch}set network.lan.ipaddr='{BAD_LAN_ADDRESS}'\n", encoding="utf-8"
    )
    try:
        result = pushed.push()
    finally:
        pushed.repository.discard()
        # The LAN was gone for a while, and the harness's connection
        # with it.
        router.disconnect()
    _assert_put_back(result, "network")
    assert (
        router.run("uci get network.lan.ipaddr"),
        router.run("cat /etc/orbyt-config/network"),
    ) == before
    assert (
        json.loads(router.run("ubus call network.interface.lan status"))["up"] is True
    )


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
        _secrets(
            pushed,
            auth_key,
            (SHARE_USER, ADDED_SHARE_USER),
            token,
            tunnel.OTHER_TOKEN,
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
            _wait_issued(router)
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
    files = router.run("ls /etc/orbyt-proxy/* /etc/honk/*").split()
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


def _is_tailscale_running(router: Router) -> bool:
    status = router.run("tailscale status --json 2>/dev/null || true")
    state: object = json.loads(status).get("BackendState") if status else None
    return state == "Running"


@spec(CAPABILITY, "A failed service's configuration restored", "Tailscale login fails")
def test_a_refused_tailscale_login_is_put_back(pushed: Pushed) -> None:
    router = pushed.router
    until(
        lambda: _is_tailscale_running(router),
        timeout=TAILSCALE_TIMEOUT,
        what="tailscale up",
    )
    before = (
        router.run("tailscale ip -4"),
        router.run("cat /etc/orbyt-config/tailscale"),
    )
    pushed.repository.write_secrets(_secrets(pushed, REFUSED_KEY))
    try:
        result = pushed.push()
    finally:
        pushed.repository.discard()
    _assert_put_back(result, "tailscale")
    until(
        lambda: _is_tailscale_running(router),
        timeout=TAILSCALE_TIMEOUT,
        what="tailscale back",
    )
    assert (
        router.run("tailscale ip -4"),
        router.run("cat /etc/orbyt-config/tailscale"),
    ) == before


@contextmanager
def _command_ahead_of_reloads(router: Router, package: str) -> Generator[None]:
    """Have procd run a slow command ahead of the reloads.

    The command runs on a change to ``package``.
    """
    condition = [
        "if",
        ["eq", "package", package],
        ["run_script", "/bin/sleep", str(AHEAD_SECONDS)],
    ]
    service = {"name": AHEAD, "triggers": [["config.change", condition, 0]]}
    router.run(f"ubus call service set {shlex.quote(json.dumps(service))}")
    try:
        yield
    finally:
        router.run(f'ubus call service delete \'{{"name": "{AHEAD}"}}\'')


@spec(
    CAPABILITY,
    "Every reloaded service checked",
    "A service that stops with its new configuration",
)
def test_a_service_that_stops_is_put_back(pushed: Pushed) -> None:
    router = pushed.router
    before = router.run("uci get uhttpd.main.home")
    assert router.returncode("pidof uhttpd >/dev/null") == 0
    template = pushed.repository.directory / "uci" / "uhttpd.uci.tmpl"
    template.write_text(f"set uhttpd.main.home='{NO_DOCROOT}'\n", encoding="utf-8")
    try:
        with _command_ahead_of_reloads(router, "uhttpd"):
            result = pushed.push()
    finally:
        pushed.repository.discard()
    _assert_put_back(result, "uhttpd")
    assert router.run("uci get uhttpd.main.home") == before
    until(
        lambda: router.returncode("pidof uhttpd >/dev/null") == 0,
        timeout=TAILSCALE_TIMEOUT,
        what="uhttpd running",
    )


@spec(CAPABILITY, "Every reloaded service checked", "A daemon that restarts by itself")
def test_a_daemon_restarting_by_itself_fails_no_push(pushed: Pushed) -> None:
    router, repository = pushed.router, pushed.repository
    service = {"name": FLAPPING, "instances": {"flapping": FLAPPING_INSTANCE}}
    router.run(f"ubus call service set {shlex.quote(json.dumps(service))}")
    # The proxy's push restarts honk, and waits until every other daemon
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
    "A failed service's configuration restored",
    "honk off before a failed push",
)
def test_a_honk_that_was_off_is_put_back_off(pushed: Pushed) -> None:
    router = pushed.router
    router.run("/etc/init.d/honk disable && /etc/init.d/honk stop")
    # A honk that does not come back while it starts at boot: its check
    # fails then, and passes once it is off again, as its own check
    # does.
    router.run(
        f"cp {HONK.healthcheck} {HONK.healthcheck}.real && printf '%s\\n' '#!/bin/sh'"
        f" '/etc/init.d/honk enabled || exit 0' 'exit 1' >{HONK.healthcheck}"
    )
    rendered = router.run(f"sha256sum {HONK.rendered}")
    pushed.repository.write_proxy(PROXY_FILE, f"{PROXY_MODEL}# Pushed again.\n")
    try:
        result = pushed.push()
        _assert_put_back(result, "proxy")
        assert router.returncode("/etc/init.d/honk enabled") != 0
        assert router.run("pidof honk-core || true") == ""
        assert (
            _proxy_model_sha256(router)
            == hashlib.sha256(PROXY_MODEL.encode()).hexdigest()
        )
        assert router.run(f"sha256sum {HONK.rendered}") == rendered
    finally:
        pushed.repository.discard()
        router.run(
            f"mv {HONK.healthcheck}.real {HONK.healthcheck}"
            " && /etc/init.d/honk enable && /etc/init.d/honk start"
        )
        wait_proxy(router)


def _refused_key(pushed: Pushed, section: str, line: str) -> None:
    """Push the test model with ``line`` in its table ``section``.

    Assert that the push refuses it, naming the key the model does not
    know and its file.
    """
    model = PROXY_MODEL + NATIVE_API
    header = f"[{section}]\n"
    assert header in model, section
    result = _refused(pushed, model.replace(header, f"{header}{line}\n", 1))
    key = line.split("=", 1)[0].strip()
    assert f"unknown field `{key}`" in result.stderr, result.stderr
    assert f"{PROXY_FILE}.toml is no part of a model" in result.stderr


@spec(CAPABILITY, FIRMWARE_SETTINGS, "User config sets lan_interface")
def test_lan_interface_is_the_firmware_s(pushed: Pushed) -> None:
    _refused_key(pushed, "general", 'lan_interface = "br-lan"')


@spec(CAPABILITY, FIRMWARE_SETTINGS, "User config sets data_dir")
def test_data_dir_is_the_firmware_s(pushed: Pushed) -> None:
    _refused_key(pushed, "general", 'data_dir = "/etc/honk"')


@spec(
    CAPABILITY,
    "The proxy's native API only with a token",
    "Native API with password login",
)
def test_the_native_api_takes_no_password_login(pushed: Pushed) -> None:
    _refused_key(pushed, "api", "password_auth = true")


@spec(
    CAPABILITY,
    "The proxy's native API only with a token",
    "Native API with configuration writes",
)
def test_the_native_api_writes_no_configuration(pushed: Pushed) -> None:
    _refused_key(pushed, "api", "config_write = true")


@spec(
    CAPABILITY,
    "The proxy's native API only with a token",
    "Native API with a blank token",
)
def test_the_native_api_takes_no_blank_token(pushed: Pushed) -> None:
    model = (PROXY_MODEL + NATIVE_API).replace(
        f'secret = "{NATIVE_API_TOKEN}"', 'secret = " "'
    )
    result = _refused(pushed, model)
    assert "api.secret" in result.stderr, result.stderr


@spec(CAPABILITY, "SSH key authentication only", "No SSH key configured")
def test_no_password_login(pushed: Pushed, tmp_path: Path) -> None:
    router = pushed.router
    # A key the router does not know; root has a password it could log
    # in with.
    unknown = tmp_path / "unknown"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", unknown], check=True
    )
    router.run(
        f"printf '%s\\n%s\\n' {ROOT_PASSWORD} {ROOT_PASSWORD} | passwd root >/dev/null"
    )
    passwords = "logread -e 'Bad password' | wc -l"
    before = (_state(router), router.run(passwords))
    try:
        result = pushed.repository.push(router.address, unknown)
    finally:
        router.run("passwd -d root >/dev/null")
    assert result.returncode != 0
    assert "cannot log in" in result.stderr
    # Not one password was tried.
    assert (_state(router), router.run(passwords)) == before


def _refused_with_pin(
    pushed: Pushed, key: Path | None
) -> subprocess.CompletedProcess[str]:
    """Push with ``key`` pinned as the router's host key, or none.

    The push must fail and change nothing; the router's own key is
    pinned again afterwards.
    """
    router = pushed.router
    known_hosts = pushed.repository.directory / "known_hosts"
    before = _state(router)
    if key is None:
        known_hosts.unlink()
    else:
        public = key.with_name(f"{key.name}.pub").read_text(encoding="utf-8")
        kind, value, *_ = public.split()
        known_hosts.write_text(f"router {kind} {value}\n", encoding="utf-8")
    try:
        result = pushed.repository.push(router.address, pushed.identity, trust=False)
    finally:
        pushed.repository.trust(router.address)
    assert result.returncode != 0
    assert _state(router) == before
    return result


@spec(
    CAPABILITY,
    "Only the router whose host key is pinned",
    "A router whose host key is not the pinned one",
)
def test_a_router_of_another_host_key_is_refused(
    pushed: Pushed, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", other], check=True
    )
    result = _refused_with_pin(pushed, other)
    assert "Host key verification failed" in result.stderr, result.stderr
    assert f"cannot log in to {pushed.router.address}" in result.stderr


@spec(CAPABILITY, "Only the router whose host key is pinned", "No host key pinned")
def test_a_push_without_a_pinned_host_key_is_refused(pushed: Pushed) -> None:
    result = _refused_with_pin(pushed, None)
    assert "holds no host key of the router" in result.stderr, result.stderr
    assert f"just config-trust {pushed.router.address}" in result.stderr


@spec(
    CAPABILITY,
    "Values for a shell or an account in their form",
    "A value that would reach a shell or an account",
)
@pytest.mark.parametrize(
    ("secrets", "refusal"),
    [
        pytest.param(
            {"tailscale": {"login_server": f"{HEADSCALE_URL} --exit-node=100.64.0.9"}},
            "tailscale.login_server is no https URL",
            id="login server with an option",
        ),
        pytest.param(
            {"tailscale": {"login_server": "http://headscale.test"}},
            "tailscale.login_server is no https URL",
            id="login server over http",
        ),
        pytest.param(
            {"smb": {"users": [{"name": "share:0:0", "password": "secret"}]}},
            "smb.users: a name is lowercase letters",
            id="share user with passwd fields",
        ),
        pytest.param(
            {"smb": {"users": [{"name": "share", "password": "one\nother 1"}]}},
            "a password is a line of its own",
            id="password of two lines",
        ),
    ],
)
def test_a_value_for_a_shell_or_an_account_is_refused(
    pushed: Pushed, secrets: dict[str, dict[str, object]], refusal: str
) -> None:
    router = pushed.router
    before = _state(router)
    written = pushed.repository.read_secrets()
    for section, values in secrets.items():
        written[section] = written.get(section, {}) | values
    pushed.repository.write_secrets(written)
    try:
        result = pushed.push()
    finally:
        pushed.repository.discard()
    assert result.returncode != 0
    assert refusal in result.stderr, result.stderr
    assert _state(router) == before


@spec(
    CAPABILITY,
    "Share users are accounts of their own",
    "A share user named as a system account",
)
def test_a_system_account_is_no_share_user(pushed: Pushed) -> None:
    router = pushed.router
    accounts = router.run(
        "cat /etc/passwd /etc/group /etc/ksmbd/ksmbdpwd.db | sha256sum"
    )
    # Only the share users change: the other services stay as pushed.
    written = pushed.repository.read_secrets()
    written["smb"]["users"].append({"name": "network", "password": "taken-over-1"})
    pushed.repository.write_secrets(written)
    try:
        result = pushed.push()
    finally:
        pushed.repository.discard()
    _assert_put_back(result, "smb")
    assert "smb: network is a system account, not a share user" in result.stderr
    assert (
        router.run("cat /etc/passwd /etc/group /etc/ksmbd/ksmbdpwd.db | sha256sum")
        == accounts
    )


@spec(CAPABILITY, "Secrets committed encrypted", "A Pod in plain text")
def test_a_pod_in_plain_text_is_refused(pushed: Pushed) -> None:
    router = pushed.router
    before = _state(router)
    (pushed.repository.directory / "pods" / "app.yaml").write_text(
        "apiVersion: v1\nkind: Pod\nmetadata:\n  name: app\n", encoding="utf-8"
    )
    try:
        result = pushed.push()
    finally:
        pushed.repository.discard()
    assert result.returncode != 0
    assert "pods/app.yaml is in plain text: encrypt it as pods/app.yaml.enc" in (
        result.stderr
    )
    assert _state(router) == before


@spec(CAPABILITY, "Secrets committed encrypted", "The proxy's model in plain text")
def test_a_proxy_model_in_plain_text_is_refused(pushed: Pushed) -> None:
    router = pushed.router
    before = _state(router)
    (pushed.repository.directory / "proxy" / "rules.toml").write_text(
        PROXY_MODEL, encoding="utf-8"
    )
    try:
        result = pushed.push()
    finally:
        pushed.repository.discard()
    assert result.returncode != 0
    assert (
        "proxy/rules.toml is in plain text: encrypt it as proxy/rules.toml.enc"
        in result.stderr
    )
    assert _state(router) == before


@spec(
    CAPABILITY,
    "Configuration persists across A/B upgrades",
    "Upgrade to the other slot",
)
def test_the_configuration_survives_an_upgrade(
    pushed: Pushed, upgrade_image: Path
) -> None:
    router = pushed.router
    until(
        lambda: _is_tailscale_running(router),
        timeout=TAILSCALE_TIMEOUT,
        what="tailscale up",
    )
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
    assert (
        _proxy_model_sha256(router) == hashlib.sha256(PROXY_MODEL.encode()).hexdigest()
    )
    assert router.returncode("/etc/init.d/honk enabled") == 0
    wait_proxy(router)
    until(
        lambda: _is_tailscale_running(router),
        timeout=TAILSCALE_TIMEOUT,
        what="tailscale up",
    )
    assert router.run("tailscale ip -4") == tailnet_address
    assert (
        router.returncode(f"grep -q '^{SHARE_USER['name']}:' /etc/ksmbd/ksmbdpwd.db")
        == 0
    )
    # The new slot knows what was pushed, and keeps the router's host
    # key: pushing again, to the key pinned before, changes nothing.
    again = pushed.repository.push(router.address, pushed.identity, trust=False)
    assert again.returncode == 0, again.stderr
    for service in SERVICES:
        assert f"{service}: unchanged" in again.stderr


def _workstation(tmp_path: Path, system: str) -> dict[str, str]:
    """Return the environment of a workstation of ``system`` (uname -s).

    Its home is ``tmp_path``/home, holding no key, and neither variable
    that names sops's key file is set.
    """
    directory = tmp_path / "bin"
    directory.mkdir()
    (directory / "uname").write_text(f"#!/bin/sh\necho {system}\n", encoding="utf-8")
    (directory / "uname").chmod(0o755)
    environment = {
        name: value
        for name, value in os.environ.items()
        if name not in {"SOPS_AGE_KEY_FILE", "XDG_CONFIG_HOME"}
    }
    return {
        **environment,
        "HOME": str(tmp_path / "home"),
        "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}",
    }


def _recipients(key: Path) -> list[str]:
    """Return the recipients of the key file's keys, in its order."""
    return process.run("age-keygen", "-y", key).split()


def _named(repository: Path) -> str:
    """Return the recipient the repository's .sops.yaml names."""
    sops = (repository / ".sops.yaml").read_text(encoding="utf-8")
    (recipient,) = [
        line.split(":", 1)[1].strip()
        for line in sops.splitlines()
        if line.strip().startswith("age:")
    ]
    return recipient


@spec(
    CAPABILITY, "A post-quantum key where sops reads it", "A repository without a key"
)
@pytest.mark.parametrize(
    ("variable", "system", "place"),
    [
        ("SOPS_AGE_KEY_FILE", "Darwin", "keys/age.txt"),
        ("XDG_CONFIG_HOME", "Darwin", "xdg/sops/age/keys.txt"),
        (None, "Darwin", "Library/Application Support/sops/age/keys.txt"),
        (None, "Linux", ".config/sops/age/keys.txt"),
    ],
    ids=["SOPS_AGE_KEY_FILE", "XDG_CONFIG_HOME", "macOS", "Linux"],
)
def test_a_repository_without_a_key_gets_a_post_quantum_one(
    tmp_path: Path, variable: str | None, system: str, place: str
) -> None:
    environment = _workstation(tmp_path, system)
    home = tmp_path / "home"
    key = home / place
    if variable == "SOPS_AGE_KEY_FILE":
        environment[variable] = str(key)
    elif variable == "XDG_CONFIG_HOME":
        environment[variable] = str(home / "xdg")
    repository = tmp_path / "config"
    process.run(REPO_DIR / "scripts" / "config-init.sh", repository, env=environment)
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    (recipient,) = _recipients(key)
    assert recipient.startswith("age1pq1")
    assert _named(repository) == recipient
    process.run(
        "sops",
        "decrypt",
        repository / "secrets" / "secrets.enc.yaml",
        env={**environment, "SOPS_AGE_KEY_FILE": str(key)},
    )


@spec(
    CAPABILITY,
    "A post-quantum key where sops reads it",
    "A key file moving to a post-quantum key",
)
def test_a_moving_key_file_s_post_quantum_key_is_taken(tmp_path: Path) -> None:
    key = tmp_path / "keys.txt"
    process.run("age-keygen", "-pq=false", "-o", tmp_path / "x25519.txt")
    process.run("age-keygen", "-pq", "-o", tmp_path / "pq.txt")
    key.write_bytes(
        (tmp_path / "x25519.txt").read_bytes() + (tmp_path / "pq.txt").read_bytes()
    )
    environment = {**_workstation(tmp_path, "Linux"), "SOPS_AGE_KEY_FILE": str(key)}
    repository = tmp_path / "config"
    result = subprocess.run(
        [REPO_DIR / "scripts" / "config-init.sh", repository],
        capture_output=True,
        encoding="utf-8",
        check=True,
        env=environment,
    )
    classical, post_quantum = _recipients(key)
    assert _named(repository) == post_quantum
    assert classical not in (repository / ".sops.yaml").read_text(encoding="utf-8")
    assert "X25519 alone" not in result.stderr


@spec(
    CAPABILITY,
    "A post-quantum key where sops reads it",
    "A key file without a post-quantum key",
)
def test_a_key_file_without_a_post_quantum_key_is_named(tmp_path: Path) -> None:
    key = tmp_path / "keys.txt"
    process.run("age-keygen", "-pq=false", "-o", key)
    environment = {**_workstation(tmp_path, "Linux"), "SOPS_AGE_KEY_FILE": str(key)}
    repository = tmp_path / "config"
    result = subprocess.run(
        [REPO_DIR / "scripts" / "config-init.sh", repository],
        capture_output=True,
        encoding="utf-8",
        check=True,
        env=environment,
    )
    (recipient,) = _recipients(key)
    assert not recipient.startswith("age1pq1")
    assert _named(repository) == recipient
    assert "the secrets are encrypted to X25519 alone" in result.stderr
