"""services/file-sharing: ksmbd on the LAN only, SMB 3 with a password.

The shares are on the data disk.

smbclient connects from a LAN client, from the internet side, from
wg-peer over WireGuard and from ts-peer over the tailnet; only the LAN
gets an answer. The LAN client looks for the router as Windows does,
by WS-Discovery, and as Apple devices do, by mDNS.
"""

import json
import shlex
import subprocess
import urllib.parse
from typing import TYPE_CHECKING, cast

import pytest

from orbyt_tests import spec
from orbyt_tests.device.paths import scratch
from orbyt_tests.device.privileges import DAEMON_TIMEOUT, jailed, privileges, user_id
from orbyt_tests.device.storage import (
    announce,
    boot_disk_entries,
    mount_options,
    wait_mounted,
)
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.net import ROUTER_ADDRESS
from orbyt_tests.services.datapath import proxy_start, proxy_stop, wait_proxy

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.services.datapath import Online
    from orbyt_tests.services.vpn import Tailnet, WireGuard

CAPABILITY = "services/file-sharing"
SHARE = "shares"
SMB_TIMEOUT = 60
SMB_USER = ("smbuser", "smb-secret-1")
# From the disk's removal to a stopped service, with nothing else for
# procd to run: its unmount trigger comes a second after blockd's event,
# then the reload.
STOP_TIMEOUT = 30
# What the disk's return sets off, for procd to run one at a time: the
# restarts of the services on it among them.
QUEUE_TIMEOUT = 180
# A mount hotplug script that asks for a reload and holds the unmount up
# for as long as it can: blockd waits for the scripts before it answers
# block, which unmounts then, after 3 s at the most. The reload starts a
# second after it is asked for, and looks at the mount points about a
# second later.
SLOW_SCRIPT = "/etc/hotplug.d/mount/00-slow"
SLOW_SECONDS = 3
RELOAD_EVENT = json.dumps({"type": "config.change", "data": {"package": "ksmbd"}})
# Mount points within one another, in fstab but mounted by the test
# alone (tmpfs).
OUTER = scratch("outer")
INNER = f"{OUTER}/inner"
NESTED_SHARE = "nested"
KSMBD_CONF = "/var/etc/ksmbd/ksmbd.conf"
# The announcer, an instance of the SMB service's on the LAN, under its
# own user (rust-daemons D4, D5); the LAN client's port, where it looks
# for the router.
SERVICE = "ksmbd"
ANNOUNCER = "orbyt-discovery"
ANNOUNCER_INSTANCE = "discovery_lan"
CLIENT_PORT = "eth0"
# What Apple devices look for, and the port they find it at.
SMB_SERVICES = "_smb._tcp.local"
SMB_PORT = 445


@pytest.fixture(scope="module")
def smb_user(data_disk: Disk, module_router: Router) -> tuple[str, str]:
    """Add a share user, a system account without a login.

    Return its name and its SMB password.
    """
    del data_disk  # the share is on it
    user, password = SMB_USER
    module_router.run(
        f"echo '{user}:x:1000:1000::/var:/bin/false' >>/etc/passwd"
        f" && echo '{user}:x:1000:' >>/etc/group"
        f" && ksmbd.adduser -a -p {shlex.quote(password)} {user}"
        " && /etc/init.d/ksmbd restart"
    )
    # The daemon comes before the kernel server listens: wait for both.
    until(
        lambda: (
            module_router.returncode("pidof ksmbd.mountd >/dev/null") == 0
            and module_router.run("ss -Htln 'sport = :445'") != ""
        ),
        timeout=SMB_TIMEOUT,
        what="ksmbd listening",
    )
    return SMB_USER


def _wait_queue_empty(router: Router) -> None:
    """Wait until procd has run every trigger command it was given."""
    until(
        lambda: not router.trigger_commands(),
        timeout=QUEUE_TIMEOUT,
        what="procd's trigger commands run",
    )


@pytest.fixture(scope="module")
def sharing(online: Online, smb_user: tuple[str, str]) -> Online:
    """Return the router online, sharing the data disk with the user.

    procd has run what the setup set off.
    """
    del smb_user  # added for the module
    _wait_queue_empty(online.router)
    return online


@pytest.fixture(autouse=True)
def settled(sharing: Online) -> Iterator[None]:
    """Leave procd with nothing to run after each test.

    What a test set off, procd has run before the next test starts,
    which can then act on what comes next (test-hygiene D4).
    """
    yield
    _wait_queue_empty(sharing.router)


def _smbclient(client: Netns, *args: str) -> tuple[int, str]:
    """Run smbclient in ``client``; return its status and output.

    It runs with its defaults and no smb.conf.
    """
    result = subprocess.run(
        client.argv("smbclient", "--configfile=/dev/null", *args),
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=SMB_TIMEOUT,
    )
    return result.returncode, result.stdout + result.stderr


def _sharing_state(router: Router) -> str:
    """Return what the router shows of the SMB service and its disk.

    It is for a wait that timed out.
    """
    commands = (
        "grep ' /mnt/data ' /proc/mounts",
        "grep -w ksmbd /proc/modules",
        "pidof ksmbd.mountd",
        "logread -e ksmbd | tail -n 20",
        # procd runs one trigger command at a time: one that hangs holds
        # up the rest.
        "ubus call service trigger_commands",
        'ubus call service list \'{"name": "ksmbd", "verbose": true}\'',
    )
    return router.run(
        "; ".join(f"echo '$ {command}'; {command}" for command in commands) + "; true"
    )


def _wait(
    router: Router, probe: Callable[[], object], *, timeout: float, what: str
) -> None:
    """Wait for ``probe``; if it times out, show the SMB state."""
    until(probe, timeout=timeout, what=what, notes=lambda: [_sharing_state(router)])


def _wait_stopped(router: Router) -> None:
    """Wait until the SMB service no longer runs."""
    _wait(
        router,
        lambda: (
            router.returncode("pidof ksmbd.mountd || [ -e /sys/module/ksmbd ]") != 0
        ),
        timeout=STOP_TIMEOUT,
        what="the SMB service stopped",
    )


def _list(
    client: Netns, server: str, user: tuple[str, str], *options: str
) -> tuple[int, str]:
    """List ``server``'s shares as ``user``."""
    return _smbclient(
        client, "--list", f"//{server}", f"--user={user[0]}%{user[1]}", *options
    )


@spec(CAPABILITY, "LAN-only service", "Access from the LAN")
def test_lan_sees_the_shares(sharing: Online, smb_user: tuple[str, str]) -> None:
    code, output = _list(sharing.client(), ROUTER_ADDRESS, smb_user)
    assert code == 0, output
    assert SHARE in output.split()
    # The image (/rom) holds no share user: the test added the one there
    # is.
    assert sharing.router.returncode("test -s /rom/etc/ksmbd/ksmbdpwd.db") != 0
    # SMB 3 end to end: into the share.
    code, output = _smbclient(
        sharing.client(),
        f"//{ROUTER_ADDRESS}/{SHARE}",
        f"--user={smb_user[0]}%{smb_user[1]}",
        "--max-protocol=SMB3",
        "--command=ls",
    )
    assert code == 0, output


@spec(CAPABILITY, "LAN-only service", "Access from the WAN or VPN")
def test_wan_and_vpn_are_refused(
    sharing: Online, smb_user: tuple[str, str], wireguard: WireGuard, tailnet: Tailnet
) -> None:
    for client, server in (
        (sharing.network["inet"], sharing.wan_address),
        (wireguard.peer, ROUTER_ADDRESS),
        (tailnet.peer, ROUTER_ADDRESS),
    ):
        code, output = _list(client, server, smb_user)
        assert code != 0, client.name
        assert "NT_STATUS_CONNECTION_REFUSED" in output, (client.name, output)


@spec(CAPABILITY, "Authentication required", "Anonymous access")
def test_anonymous_access_is_refused(sharing: Online) -> None:
    for options in (("--no-pass",), ("--user=nobody%guess",)):
        code, output = _smbclient(
            sharing.client(), f"//{ROUTER_ADDRESS}/{SHARE}", *options, "--command=ls"
        )
        assert code != 0, options
        assert (
            "NT_STATUS_LOGON_FAILURE" in output or "NT_STATUS_ACCESS_DENIED" in output
        ), output


@spec(CAPABILITY, "Protocol version", "Connect with an SMB 1 client")
def test_smb1_is_refused(sharing: Online, smb_user: tuple[str, str]) -> None:
    code, output = _list(
        sharing.client(),
        ROUTER_ADDRESS,
        smb_user,
        "--option=client min protocol=NT1",
        "--max-protocol=NT1",
    )
    assert code != 0
    assert "No compatible protocol selected by server" in output, output


@spec(CAPABILITY, "Shares on the data disk", "Data disk absent")
def test_no_shares_without_the_data_disk(
    sharing: Online, smb_user: tuple[str, str], data_disk: Disk
) -> None:
    router = sharing.router
    port = data_disk.port
    assert port is not None
    sharing.reboot(while_off=data_disk.unplug)
    try:
        assert router.returncode("pidof ksmbd.mountd >/dev/null") != 0
        code, output = _list(sharing.client(), ROUTER_ADDRESS, smb_user)
        assert code != 0
        assert "NT_STATUS_CONNECTION_REFUSED" in output, output
    finally:
        data_disk.plug(port)
        wait_mounted(router)
    until(
        lambda: _list(sharing.client(), ROUTER_ADDRESS, smb_user)[0] == 0,
        timeout=SMB_TIMEOUT,
        what="the shares back",
    )


@spec(CAPABILITY, "Shares on the data disk", "Data disk removed while sharing")
def test_shares_go_with_the_data_disk(
    sharing: Online, smb_user: tuple[str, str], data_disk: Disk
) -> None:
    router = sharing.router
    assert _list(sharing.client(), ROUTER_ADDRESS, smb_user)[0] == 0
    announce(router, data_disk, "remove")
    try:
        until(
            lambda: mount_options(router) is None,
            timeout=STOP_TIMEOUT,
            what="the disk unmounted",
        )
        _wait_stopped(router)
        assert router.run("ss -Htln 'sport = :445'") == ""
        code, output = _list(sharing.client(), ROUTER_ADDRESS, smb_user)
        assert code != 0
        assert "NT_STATUS_CONNECTION_REFUSED" in output, output
        assert boot_disk_entries(router) == []
    finally:
        announce(router, data_disk, "add")
        wait_mounted(router)
    _wait(
        router,
        lambda: _list(sharing.client(), ROUTER_ADDRESS, smb_user)[0] == 0,
        timeout=SMB_TIMEOUT,
        what="the shares back",
    )


@spec(
    CAPABILITY,
    "Shares on the data disk",
    "Data disk removed while an unmount script runs",
)
def test_shares_go_with_the_data_disk_whatever_runs_on_its_unmount(
    sharing: Online, smb_user: tuple[str, str], data_disk: Disk
) -> None:
    router = sharing.router
    assert _list(sharing.client(), ROUTER_ADDRESS, smb_user)[0] == 0
    script = (
        '[ "$ACTION" = remove ] && {\n'
        f"\tubus call service event '{RELOAD_EVENT}'\n"
        f"\tsleep {SLOW_SECONDS}\n"
        "}\n"
    )
    router.run(
        f"mkdir -p {SLOW_SCRIPT.rsplit('/', 1)[0]}"
        f" && cat >{SLOW_SCRIPT} <<'EOF'\n{script}EOF"
    )
    try:
        announce(router, data_disk, "remove")
        until(
            lambda: mount_options(router) is None,
            timeout=STOP_TIMEOUT,
            what="the disk unmounted",
        )
        # The reload came while the disk was still mounted; once it is
        # gone, the service must be too, with nothing written where the
        # disk was.
        _wait_stopped(router)
        assert boot_disk_entries(router) == []
    finally:
        router.run(f"rm -f {SLOW_SCRIPT}")
        announce(router, data_disk, "add")
        wait_mounted(router)
    until(
        lambda: _list(sharing.client(), ROUTER_ADDRESS, smb_user)[0] == 0,
        timeout=SMB_TIMEOUT,
        what="the shares back",
    )


def _is_offered(router: Router, share: str) -> bool:
    """Return whether a reloaded ksmbd offers ``share``."""
    router.run("/etc/init.d/ksmbd reload")
    return f"[{share}]" in router.run(f"cat {KSMBD_CONF}").splitlines()


@spec(CAPABILITY, "Shares on the data disk", "Share within a disk within another")
def test_a_share_within_nested_mount_points_waits_for_both(sharing: Online) -> None:
    router = sharing.router
    sections = []
    for target in (OUTER, INNER):
        section = router.run("uci add fstab mount")
        router.run(
            f"uci set fstab.{section}.target={target}"
            f" && uci set fstab.{section}.enabled=0"
        )
        sections.append(f"fstab.{section}")
    share = router.run("uci add ksmbd share")
    sections.append(f"ksmbd.{share}")
    router.run(
        f"uci set ksmbd.{share}.name={NESTED_SHARE}"
        f" && uci set ksmbd.{share}.path={INNER}/share"
        f" && uci commit fstab && uci commit ksmbd && mkdir -p {OUTER}"
        f" && mount -t tmpfs outer {OUTER} && mkdir -p {INNER}"
    )
    try:
        assert not _is_offered(router, NESTED_SHARE)
        # Both mounted, it is offered.
        router.run(f"mount -t tmpfs inner {INNER} && mkdir -p {INNER}/share")
        assert _is_offered(router, NESTED_SHARE)
    finally:
        router.run(
            f"umount {INNER} 2>/dev/null; umount {OUTER};"
            + "".join(f" uci delete {section};" for section in sections)
            + " uci commit fstab && uci commit ksmbd && /etc/init.d/ksmbd reload"
        )


def _host(router: Router) -> str:
    """Return the name the router announces: its host name's."""
    return router.run("cat /proc/sys/kernel/hostname").split(".")[0]


def _computer(router: Router) -> str:
    """Return the computer WS-Discovery's metadata names the router."""
    workgroup = router.run("uci -q get ksmbd.@globals[0].workgroup")
    return f"{_host(router)}/Workgroup:{workgroup}"


def _windows_finds(client: Netns) -> list[dict[str, object]]:
    """Return the endpoints ``client`` finds by a probe for devices."""
    found = client.probe("wsd", CLIENT_PORT)["endpoints"]
    return cast("list[dict[str, object]]", found)


def _apple_finds(client: Netns, name: str, kind: str) -> dict[str, list[str]]:
    """Return what ``client`` gets by mDNS of ``name``, by responder."""
    found = client.probe("mdns", CLIENT_PORT, name, "--type", kind)["responders"]
    return cast("dict[str, list[str]]", found)


@spec(CAPABILITY, "The shares announced on the LAN", "Found by Windows")
def test_windows_finds_the_router(sharing: Online) -> None:
    router = sharing.router
    (endpoint,) = _windows_finds(sharing.client())
    assert endpoint["computer"] == _computer(router), endpoint
    # Its metadata at the router's LAN address.
    xaddrs = cast("list[str]", endpoint["xaddrs"])
    assert [urllib.parse.urlsplit(xaddr).hostname for xaddr in xaddrs] == [
        ROUTER_ADDRESS
    ]


@spec(CAPABILITY, "The shares announced on the LAN", "Found by Apple devices")
def test_apple_devices_find_the_router(sharing: Online) -> None:
    client, host = sharing.client(), _host(sharing.router)
    service = f"{host}.{SMB_SERVICES}"
    assert _apple_finds(client, SMB_SERVICES, "PTR") == {ROUTER_ADDRESS: [service]}
    assert _apple_finds(client, service, "SRV") == {
        ROUTER_ADDRESS: [f"{host}.local:{SMB_PORT}"]
    }
    assert _apple_finds(client, f"{host}.local", "A") == {
        ROUTER_ADDRESS: [ROUTER_ADDRESS]
    }


@spec(
    CAPABILITY,
    "The shares announced on the LAN",
    "Announced beside honk's DNS listener",
)
def test_the_router_is_announced_beside_honk(sharing: Online) -> None:
    router, client = sharing.router, sharing.client()
    # honk's DNS listener takes 127.0.0.1:5353, mDNS's port, after the
    # announcer has taken its sockets, then the announcer takes them
    # again after honk.
    proxy_start(router)
    try:
        router.run(f"/etc/init.d/{SERVICE} restart")
        _wait(
            router,
            lambda: _apple_finds(client, SMB_SERVICES, "PTR"),
            timeout=SMB_TIMEOUT,
            what="the router announced by mDNS beside honk",
        )
        assert _windows_finds(client)
        wait_proxy(router)
    finally:
        proxy_stop(router)


@spec(
    CAPABILITY,
    "The shares announced on the LAN",
    "Nothing announced without the shares",
)
def test_nothing_is_announced_without_the_shares(
    sharing: Online, data_disk: Disk
) -> None:
    router, client = sharing.router, sharing.client()
    assert _windows_finds(client)
    announce(router, data_disk, "remove")
    try:
        _wait_stopped(router)
        _wait(
            router,
            lambda: ANNOUNCER_INSTANCE not in router.pids(SERVICE),
            timeout=STOP_TIMEOUT,
            what="the announcer stopped",
        )
        assert _windows_finds(client) == []
        assert _apple_finds(client, SMB_SERVICES, "PTR") == {}
    finally:
        announce(router, data_disk, "add")
        wait_mounted(router)
    _wait(
        router,
        lambda: _windows_finds(client),
        timeout=SMB_TIMEOUT,
        what="the router announced again",
    )


@spec(
    CAPABILITY,
    "The announcer without privileges",
    "Inspect the announcer's privileges",
)
def test_the_announcer_runs_without_privileges(sharing: Online) -> None:
    router = sharing.router
    jail = router.pids(SERVICE)[ANNOUNCER_INSTANCE]
    pid = until(
        lambda: jailed(router, jail), timeout=DAEMON_TIMEOUT, what="the announcer"
    )
    assert router.run(f"cat /proc/{pid}/comm") == ANNOUNCER
    held = privileges(router, pid)
    user = user_id(router, ANNOUNCER)
    assert user != 0
    assert held.users == (user,) * 4
    assert held.effective == held.permitted == held.bounding == frozenset()
    assert held.no_new_privs
