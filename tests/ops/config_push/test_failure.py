"""ops/config-push: a push that fails leaves the router as it was.

What a push can tell from the repository, or before it writes to the
router, it refuses, changing nothing. A service that does not come back
with its new configuration, or that shuts the workstation out, gets its
previous one back.
"""

import json
import shlex
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.poll import until
from orbyt_tests.services.proxy import BACKEND, PROXY_MODEL, proxy_pid, wait_proxy
from orbyt_tests.services.proxy_api import PROXY_API, PROXY_API_TOKEN
from orbyt_tests.services.pushed import PROXY_FILE, UPLOAD, Pushed
from orbyt_tests.services.vpn import HEADSCALE_URL, wait_running

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from orbyt_tests.device.router import Router

CAPABILITY = "ops/config-push"
# An address the LAN cannot come up with (netifd: INVALID_ADDRESS).
BAD_LAN_ADDRESS = "10.0.0.300/24"
# A firewall rule that keeps the LAN from the router's SSH server.
SSH_SHUT_OUT = """\
set firewall.shut_out=rule
set firewall.shut_out.src='lan'
set firewall.shut_out.proto='tcp'
set firewall.shut_out.dest_port='22'
set firewall.shut_out.target='DROP'
"""
# The requirement on the proxy's settings that the firmware sets: the
# model has no key for them, and refuses one it does not know.
FIRMWARE_SETTINGS = "Proxy user config cannot set the firmware's settings"
ROOT_PASSWORD = "not-for-config-push"
# How long a push may take to change its first service: it looks at what
# changed, and watches the router's daemons first.
CHANGE_TIMEOUT = 300
# How long procd may take to start a service it put back.
RESTART_TIMEOUT = 180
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


def _assert_put_back(result: subprocess.CompletedProcess[str], name: str) -> None:
    """Assert that the push failed and ``name`` was put back.

    It says that ``name``'s previous configuration is back.
    """
    assert result.returncode != 0, result.stderr
    assert f"{name} is back with its previous configuration" in result.stderr, (
        result.stderr
    )


def _refused(pushed: Pushed) -> str:
    """Push the repository as it is now; return why it was refused.

    The push must fail and change nothing.
    """
    before = pushed.state()
    result = pushed.push_uncommitted()
    assert result.returncode != 0, result.stderr
    assert pushed.state() == before
    return result.stderr


def _refused_model(pushed: Pushed, model: str) -> str:
    """Push ``model`` as the proxy's; return why it was refused."""
    pushed.repository.write_proxy(PROXY_FILE, model)
    return _refused(pushed)


@spec(
    CAPABILITY,
    "Validate before changing the device",
    "Syntax error in the proxy config",
)
def test_a_proxy_syntax_error_changes_nothing(pushed: Pushed) -> None:
    said = _refused_model(pushed, PROXY_MODEL.replace("[route]", "[route", 1))
    assert f"{PROXY_FILE}.toml is no part of a model" in said
    assert "TOML parse error" in said
    assert "is unchanged" in said
    assert pushed.router.returncode(f"test -e {UPLOAD}") != 0


@spec(
    CAPABILITY,
    "Validate before changing the device",
    "Configuration the proxy would refuse",
)
def test_a_model_the_engine_refuses_changes_nothing(pushed: Pushed) -> None:
    # It parses, and routes to a group the model does not declare.
    model = PROXY_MODEL.replace('to = "proxy"', f'to = "{MISSING_GROUP}"', 1)
    said = _refused_model(pushed, model)
    assert f'"{MISSING_GROUP}" is no group, direct or block' in said
    assert f"the model does not render for {BACKEND.name}" in said


@spec(
    CAPABILITY,
    "A push commits only its own changes",
    "Uncommitted change to a pushed package",
)
def test_a_push_beside_an_uncommitted_change_to_its_package_is_refused(
    pushed: Pushed,
) -> None:
    router = pushed.router
    template = pushed.repository.template("network")
    batch = template.read_text(encoding="utf-8")
    template.write_text(f"{batch}set network.wan.mtu='1480'\n", encoding="utf-8")
    router.run("uci set network.wan.mtu=1400")
    try:
        said = _refused(pushed)
        assert "uncommitted changes to network" in said, said
        assert "is unchanged" in said, said
        assert "network.wan.mtu='1400'" in router.run("uci changes network")
    finally:
        router.run("uci revert network")


@spec(CAPABILITY, "A service that fails put back as it was", "Service reload fails")
def test_a_service_that_fails_is_put_back(pushed: Pushed) -> None:
    router = pushed.router
    before = (
        router.run("uci get network.lan.ipaddr"),
        router.run("cat /etc/orbyt-config/network"),
    )
    # A batch uci takes but the LAN cannot come up with: without the
    # rollback, the router would be out of reach from the LAN.
    template = pushed.repository.template("network")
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


@spec(
    CAPABILITY,
    "The device reachable after each service",
    "A push that cuts the device off",
)
def test_a_push_that_shuts_ssh_out_is_put_back(pushed: Pushed) -> None:
    # Every service runs on with it, and the connections that are there
    # do too: only a new one tells.
    pushed.repository.template("firewall").write_text(SSH_SHUT_OUT, encoding="utf-8")
    result = pushed.push_uncommitted()
    _assert_put_back(result, "firewall")
    assert "no new connection has reached the router" in result.stderr, result.stderr
    router = pushed.router
    assert router.is_reachable()
    assert router.returncode("uci -q get firewall.shut_out") != 0


@spec(
    CAPABILITY,
    "A push cut short undone",
    "The power cut while a service changes",
)
def test_a_push_the_power_cut_ended_is_undone(pushed: Pushed) -> None:
    router = pushed.router
    # With the rule no new connection reaches the router, and after a
    # boot every connection is new.
    pushed.repository.template("firewall").write_text(SSH_SHUT_OUT, encoding="utf-8")
    with ThreadPoolExecutor(max_workers=1) as pool:
        pushing = pool.submit(pushed.push_uncommitted)
        until(
            lambda: router.returncode("uci -q get firewall.shut_out") == 0,
            timeout=CHANGE_TIMEOUT,
            what="the rule in the firewall's configuration",
        )
        router.disconnect()
        router.emulator.power_cut()
        router.emulator.power_on()
        router.wait_ready()
        result = pushing.result()
    assert result.returncode != 0
    assert "the push is no longer on" in result.stderr, result.stderr
    assert router.returncode("uci -q get firewall.shut_out") != 0
    pushed.online.reconnected()


@spec(CAPABILITY, "A service that fails put back as it was", "Tailscale login fails")
def test_a_refused_tailscale_login_is_put_back(pushed: Pushed) -> None:
    router = pushed.router
    wait_running(router)
    before = (
        router.run("tailscale ip -4"),
        router.run("cat /etc/orbyt-config/tailscale"),
    )
    pushed.repository.write_secrets(pushed.secrets(REFUSED_KEY))
    result = pushed.push_uncommitted()
    _assert_put_back(result, "tailscale")
    wait_running(router)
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
    template = pushed.repository.template("uhttpd")
    template.write_text(f"set uhttpd.main.home='{NO_DOCROOT}'\n", encoding="utf-8")
    with _command_ahead_of_reloads(router, "uhttpd"):
        result = pushed.push_uncommitted()
    _assert_put_back(result, "uhttpd")
    assert router.run("uci get uhttpd.main.home") == before
    until(
        lambda: router.returncode("pidof uhttpd >/dev/null") == 0,
        timeout=RESTART_TIMEOUT,
        what="uhttpd running",
    )


@spec(
    CAPABILITY,
    "A service that fails put back as it was",
    "The proxy off before a failed push",
)
def test_a_proxy_that_was_off_is_put_back_off(pushed: Pushed) -> None:
    router = pushed.router
    service, healthcheck = BACKEND.service, BACKEND.healthcheck
    router.run(f"{service} disable && {service} stop")
    # A proxy that does not come back while it starts at boot: its check
    # fails then, and passes once it is off again, as its own check
    # does.
    router.run(
        f"cp {healthcheck} {healthcheck}.real && printf '%s\\n' '#!/bin/sh'"
        f" '{service} enabled || exit 0' 'exit 1' >{healthcheck}"
    )
    rendered = router.run(f"sha256sum {BACKEND.rendered}")
    pushed.repository.write_proxy(PROXY_FILE, f"{PROXY_MODEL}# Pushed again.\n")
    try:
        result = pushed.push()
        _assert_put_back(result, "proxy")
        assert router.returncode(f"{service} enabled") != 0
        assert proxy_pid(router) == ""
        assert pushed.has_test_model()
        assert router.run(f"sha256sum {BACKEND.rendered}") == rendered
    finally:
        pushed.repository.discard()
        router.run(
            f"mv {healthcheck}.real {healthcheck}"
            f" && {service} enable && {service} start"
        )
        wait_proxy(router)


def _refused_key(pushed: Pushed, section: str, line: str) -> None:
    """Push the test model with ``line`` in its table ``section``.

    Assert that the push refuses it, naming the key the model does not
    know and its file.
    """
    model = PROXY_MODEL + PROXY_API
    header = f"[{section}]\n"
    assert header in model, section
    said = _refused_model(pushed, model.replace(header, f"{header}{line}\n", 1))
    key = line.split("=", 1)[0].strip()
    assert f"unknown field `{key}`" in said, said
    assert f"{PROXY_FILE}.toml is no part of a model" in said


@spec(CAPABILITY, FIRMWARE_SETTINGS, "User config sets lan_interface")
def test_lan_interface_is_the_firmware_s(pushed: Pushed) -> None:
    _refused_key(pushed, "general", 'lan_interface = "br-lan"')


@spec(CAPABILITY, FIRMWARE_SETTINGS, "User config sets data_dir")
def test_data_dir_is_the_firmware_s(pushed: Pushed) -> None:
    _refused_key(pushed, "general", 'data_dir = "/root"')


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
    model = (PROXY_MODEL + PROXY_API).replace(
        f'secret = "{PROXY_API_TOKEN}"', 'secret = " "'
    )
    said = _refused_model(pushed, model)
    assert "api.secret" in said, said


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
    before = (pushed.state(), router.run(passwords))
    try:
        result = pushed.repository.push(router.address, unknown)
    finally:
        router.run("passwd -d root >/dev/null")
    assert result.returncode != 0
    assert "cannot log in" in result.stderr
    # Not one password was tried.
    assert (pushed.state(), router.run(passwords)) == before


def _refused_with_pin(
    pushed: Pushed, key: Path | None
) -> subprocess.CompletedProcess[str]:
    """Push with ``key`` pinned as the router's host key, or none.

    The push must fail and change nothing; the router's own key is
    pinned again afterwards.
    """
    router = pushed.router
    known_hosts = pushed.repository.directory / "known_hosts"
    before = pushed.state()
    if key is None:
        known_hosts.unlink()
    else:
        public = key.with_name(f"{key.name}.pub").read_text(encoding="utf-8")
        kind, value, *_ = public.split()
        known_hosts.write_text(f"router {kind} {value}\n", encoding="utf-8")
    try:
        result = pushed.push(trust=False)
    finally:
        pushed.repository.trust(router.address)
    assert result.returncode != 0
    assert pushed.state() == before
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
    written = pushed.repository.read_secrets()
    for section, values in secrets.items():
        written[section] = written.get(section, {}) | values
    pushed.repository.write_secrets(written)
    said = _refused(pushed)
    assert refusal in said, said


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
    written = pushed.repository.read_secrets()
    written["smb"]["users"].append({"name": "network", "password": "taken-over-1"})
    pushed.repository.write_secrets(written)
    said = _refused(pushed)
    assert "smb: network is a system account, not a share user" in said, said
    assert (
        router.run("cat /etc/passwd /etc/group /etc/ksmbd/ksmbdpwd.db | sha256sum")
        == accounts
    )


@spec(CAPABILITY, "Secrets committed encrypted", "A Pod in plain text")
def test_a_pod_in_plain_text_is_refused(pushed: Pushed) -> None:
    (pushed.repository.directory / "pods" / "app.yaml").write_text(
        "apiVersion: v1\nkind: Pod\nmetadata:\n  name: app\n", encoding="utf-8"
    )
    said = _refused(pushed)
    assert "pods/app.yaml is in plain text: encrypt it as pods/app.yaml.enc" in said


@spec(CAPABILITY, "Secrets committed encrypted", "The proxy's model in plain text")
def test_a_proxy_model_in_plain_text_is_refused(pushed: Pushed) -> None:
    (pushed.repository.directory / "proxy" / "rules.toml").write_text(
        PROXY_MODEL, encoding="utf-8"
    )
    said = _refused(pushed)
    assert (
        "proxy/rules.toml is in plain text: encrypt it as proxy/rules.toml.enc" in said
    )
