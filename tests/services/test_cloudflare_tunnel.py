"""services/cloudflare-tunnel: the connector to a Cloudflare Tunnel.

The module's router runs the tunnel the config push's template holds,
written as the push writes it, with a token of Cloudflare's form. The
emulated internet names Cloudflare's edge as Cloudflare's DNS does and
records who dials it; it answers nothing, so the connector dials on and
no tunnel comes up: what one carries is not the router's part. Each test
leaves the connector running with the module's token.
"""

import json
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.arguments import command_lines
from orbyt_tests.device.paths import ROOT_ALONE
from orbyt_tests.device.privileges import privileges, user_id
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare_edge
from orbyt_tests.sandbox.internet import CLOUDFLARE_EDGE
from orbyt_tests.services import tunnel
from orbyt_tests.services.tunnel import Preset, Tunnel

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.services.online import Online

CAPABILITY = "services/cloudflare-tunnel"
OPTION = f"uci -q get {tunnel.SERVICE}.config"
# The router's ports the internet is refused at, with a tunnel or
# without: the web interface's, and SSH's.
REFUSED_PORTS = (22, 80, 443)
# The sockets the connector listens on, one a line: local address and
# port.
LISTENING = f"netstat -ltnp 2>/dev/null | awk '/{tunnel.SERVICE}/ {{ print $4 }}'"
LOG_FILES = f"find /var/log -name '{tunnel.SERVICE}*'"
MENU = "/usr/share/luci/menu.d/luci-app-cloudflared.json"
ACL = "/usr/share/rpcd/acl.d/luci-app-cloudflared.json"
VIEWS = "/www/luci-static/resources/view/cloudflared"
# LuCI's Simplified Chinese catalogue of the page.
CATALOGUE = "/usr/lib/lua/luci/i18n/cloudflared.zh-cn.lmo"
# The system log's last lines, as LuCI's log view asks for them.
LOG_READ = 'ubus call log read \'{"lines":1000,"stream":false,"oneshot":true}\''


def _refused(online: Online) -> dict[int, object]:
    """Return what the internet gets at each of the router's ports."""
    return {
        port: online.network["inet"].probe(
            "connect", online.wan_address, "--port", str(port)
        )["connection"]
        for port in REFUSED_PORTS
    }


@pytest.fixture(scope="module")
def connector(internet_zone: Online) -> Iterator[Tunnel]:
    """Configure the tunnel as a push does, and await its first dial."""
    online = internet_zone
    router = online.router
    root = online.network.layout.cloudflare_edge
    preset = Preset(
        enabled=router.run(f"{OPTION}.enabled").strip(),
        token=router.run(f"{OPTION}.token || true").strip(),
        connector=tunnel.connector(router),
        dials=tuple(cloudflare_edge.contacts(root)),
        refused=_refused(online),
    )
    try:
        router.uci(tunnel.batch(tunnel.TOKEN), tunnel.SERVICE)
        router.run("reload_config")
        running = Tunnel(online, root, preset, ())
        running.wait_dialed()
        yield replace(running, dialed=tuple(running.dials()))
    finally:
        cloudflare_edge.forget(root)


@spec(CAPABILITY, "No tunnel until configured", "A fresh install")
def test_a_fresh_install_has_no_tunnel(connector: Tunnel) -> None:
    preset = connector.preset
    assert (preset.enabled, preset.token) == ("0", "")
    assert preset.connector is None
    assert preset.dials == ()


@spec(CAPABILITY, "A tunnel dialed out once configured", "Dialed once configured")
def test_the_edge_is_dialed_from_the_wan(connector: Tunnel) -> None:
    router = connector.router
    assert tunnel.connector(router) is not None
    # Dialed where the edge's DNS says, and by QUIC first, as the
    # connector's default has it.
    dialed = connector.dialed
    assert {dial.edge for dial in dialed} <= {address for _, address in CLOUDFLARE_EDGE}
    assert dialed[0].transport == "udp"
    assert dialed[0].quic is not None
    # The connector listens for its own metrics on the router alone,
    # and the internet is refused where it was before.
    listening = router.run(LISTENING).split()
    assert listening
    assert all(socket.startswith("127.0.0.1:") for socket in listening), listening
    assert _refused(connector.online) == connector.preset.refused
    assert set(connector.preset.refused.values()) == {"refused"}


@spec(CAPABILITY, "A tunnel dialed out once configured", "Dialed again after a redial")
def test_a_redial_s_address_dials_the_edge(connector: Tunnel) -> None:
    before = connector.online.wan_address
    cloudflare_edge.forget(connector.root)
    connector.online.redial()
    assert connector.online.wan_address != before
    connector.wait_dialed()
    assert tunnel.connector(connector.router) is not None


@spec(
    CAPABILITY,
    "The connector kept started through an outage",
    "Dialed after its names could not be resolved",
)
def test_an_outage_of_the_edge_s_names_is_outlasted(connector: Tunnel) -> None:
    router = connector.router
    resolver = "uci commit dhcp && /etc/init.d/dnsmasq restart"
    # The names go, and the connector starts into the outage, as it
    # does when the WAN comes up before its resolver answers.
    router.run(f"uci add_list {tunnel.UNRESOLVED} && {resolver}")
    try:
        router.run(f"/etc/init.d/{tunnel.SERVICE} restart")
        until(
            lambda: tunnel.respawns(router) > tunnel.DEFAULT_RESPAWNS,
            timeout=tunnel.OUTAGE_TIMEOUT,
            what="connector started again more often than procd's default allows",
            notes=lambda: [
                f"respawns: {tunnel.respawns(router)}",
                router.log(tunnel.SERVICE, lines=5),
            ],
        )
    finally:
        router.run(f"uci del_list {tunnel.UNRESOLVED} && {resolver}")
    # The names are back: the edge is dialed, by a connector no one
    # started by hand.
    cloudflare_edge.forget(connector.root)
    connector.wait_dialed()


@spec(CAPABILITY, "The tunnel token kept secret", "Readable by root alone")
def test_the_token_s_file_is_root_s_alone(connector: Tunnel) -> None:
    router = connector.router
    # Every file of the configuration and of the memory's file system
    # (/var is in it); a socket or a dangling link there is no file.
    holding = router.run(
        f"grep -rlF '{tunnel.TOKEN}' /etc /tmp 2>/dev/null || true"
    ).split()
    assert holding == [tunnel.CONFIG]
    assert router.listed(tunnel.CONFIG) == ROOT_ALONE


@spec(CAPABILITY, "The tunnel token kept secret", "No process's arguments")
def test_the_token_is_in_no_process_s_arguments(connector: Tunnel) -> None:
    router = connector.router
    pid = tunnel.connector(router)
    assert pid is not None
    commands = command_lines(router)
    assert f"{tunnel.SERVICE} tunnel" in commands
    assert tunnel.TOKEN not in commands
    # The connector holds it where its own user and root alone read.
    assert tunnel.environment(router, pid)[tunnel.TOKEN_VARIABLE] == tunnel.TOKEN
    owner = str(user_id(router, tunnel.SERVICE))
    assert router.listed(f"/proc/{pid}/environ")[:2] == ("-r--------", owner)


@spec(CAPABILITY, "The connector without privileges", "The connector's user")
def test_the_connector_runs_without_privileges(connector: Tunnel) -> None:
    router = connector.router
    pid = tunnel.connector(router)
    assert pid is not None
    held = privileges(router, pid)
    user = user_id(router, tunnel.SERVICE)
    assert user != 0
    assert held.users == (user,) * 4
    assert held.effective == held.permitted == held.bounding == frozenset()
    assert held.no_new_privs


@spec(CAPABILITY, "The tunnel token kept secret", "Not in the logs")
def test_the_token_is_in_no_log(connector: Tunnel) -> None:
    router = connector.router
    old = tunnel.connector(router)
    router.run(f"uci set {tunnel.SERVICE}.config.loglevel=debug")
    router.run(f"uci commit {tunnel.SERVICE} && reload_config")
    try:
        connector.wait_replaced(old)
        cloudflare_edge.forget(connector.root)
        connector.wait_dialed()
        logs = router.run("logread")
        files = router.run("cat /var/log/* 2>/dev/null || true")
    finally:
        debugging = tunnel.connector(router)
        router.run(f"uci set {tunnel.SERVICE}.config.loglevel=info")
        router.run(f"uci commit {tunnel.SERVICE} && reload_config")
        connector.wait_replaced(debugging)
    # The connector logged its settings and its debugging.
    assert "Settings: map[" in logs
    assert " DBG " in logs
    assert tunnel.TOKEN not in logs
    assert tunnel.TOKEN not in files


@spec(CAPABILITY, "A changed configuration takes effect", "A new token")
def test_a_new_token_replaces_the_connector(connector: Tunnel) -> None:
    router = connector.router

    def write(secret: str) -> int:
        """Configure ``secret``; return the connector that takes it."""
        old = tunnel.connector(router)
        router.uci(f"set {tunnel.SERVICE}.config.token='{secret}'", tunnel.SERVICE)
        router.run("reload_config")
        return connector.wait_replaced(old)

    try:
        pid = write(tunnel.OTHER_TOKEN)
        held = tunnel.environment(router, pid)[tunnel.TOKEN_VARIABLE]
        assert held == tunnel.OTHER_TOKEN
    finally:
        # Back on the module's token, whatever the reload did.
        write(tunnel.TOKEN)
        connector.wait_dialed()


@spec(CAPABILITY, "The connector's log in the system log", "Logged to the system log")
def test_the_connector_logs_to_the_system_log_alone(connector: Tunnel) -> None:
    router = connector.router
    logged = router.run(f"logread -e {tunnel.SERVICE}")
    assert "Starting tunnel" in logged
    assert router.run(f"{OPTION}.logfile || true").strip() == ""
    assert router.run(LOG_FILES).split() == []


@spec(CAPABILITY, "The tunnel in the web interface", "The page and its log")
def test_the_page_s_backend_gives_the_connector_s_log(connector: Tunnel) -> None:
    router = connector.router
    menu = json.loads(router.run(f"cat {MENU}"))
    assert {
        f"admin/vpn/cloudflared/{page}" for page in ("config", "tunnels", "log")
    } <= set(menu)
    for view in ("config", "tunnels", "log"):
        assert router.returncode(f"[ -s {VIEWS}/{view}.js ]") == 0, view
    assert router.returncode(f"[ -s {CATALOGUE} ]") == 0
    # The log page is LuCI's view of the system log, which its ACL
    # reads, and the system log gives it the connector's lines.
    assert "LogreadBox" in router.run(f"cat {VIEWS}/log.js")
    # The tunnels page renders a listing that failed, as one always
    # does for a tunnel run on a token, where it threw it before.
    assert "throw" not in router.run(f"cat {VIEWS}/tunnels.js")
    acl = json.loads(router.run(f"cat {ACL}"))["luci-app-cloudflared"]
    assert acl["read"]["ubus"]["log"] == ["read"]
    lines = json.loads(router.run(LOG_READ))["log"]
    assert any(tunnel.SERVICE in line["msg"] for line in lines)


@spec(CAPABILITY, "A tunnel dialed out once configured", "Disabled again")
def test_a_disabled_tunnel_stops_the_connector(connector: Tunnel) -> None:
    router = connector.router
    old = tunnel.connector(router)
    assert old is not None
    router.run(f"uci set {tunnel.SERVICE}.config.enabled=0")
    router.run(f"uci commit {tunnel.SERVICE} && reload_config")
    try:
        until(
            lambda: (
                tunnel.connector(router) is None
                and router.returncode(f"[ -d /proc/{old} ]") != 0
            ),
            timeout=tunnel.STOP_TIMEOUT,
            what="connector gone",
        )
    finally:
        router.run(f"uci set {tunnel.SERVICE}.config.enabled=1")
        router.run(f"uci commit {tunnel.SERVICE} && reload_config")
        connector.wait_replaced(None)
        connector.wait_dialed()
