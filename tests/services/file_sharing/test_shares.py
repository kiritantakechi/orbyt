"""services/file-sharing: ksmbd on the LAN only, SMB 3 with a password.

The shares are on the data disk.

smbclient connects from a LAN client, from the internet side, from
wg-peer over WireGuard and from ts-peer over the tailnet; only the LAN
gets an answer. The LAN client looks for the router as Windows does,
by WS-Discovery, and as Apple devices do, by mDNS.
"""

import json
import subprocess
import urllib.parse
from typing import TYPE_CHECKING, cast

from orbyt_tests import spec
from orbyt_tests.device.paths import scratch
from orbyt_tests.device.privileges import DAEMON_TIMEOUT, jailed, privileges, user_id
from orbyt_tests.device.storage import (
    announce,
    boot_disk_entries,
    interrupt,
    mount_options,
    wait_mounted,
)
from orbyt_tests.model import process
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import ROUTER_ADDRESS
from orbyt_tests.services import smb

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.services.online import Online
    from orbyt_tests.services.vpn import Tailnet, WireGuard

CAPABILITY = "services/file-sharing"
SHARE = "shares"
# From the disk's removal to a stopped service, with nothing else for
# procd to run: its unmount trigger comes a second after blockd's event,
# then the reload.
STOP_TIMEOUT = 30
# A mount hotplug script that asks for a reload and holds the unmount up
# for as long as it can: blockd waits for the scripts before it answers
# block, which unmounts then, after 3 s at the most. The reload starts a
# second after it is asked for, and looks at the mount points about a
# second later.
SLOW_SCRIPT = "/etc/hotplug.d/mount/00-slow"
SLOW_SECONDS = 3
RELOAD_EVENT = json.dumps(
    frozendict({"type": "config.change", "data": frozendict({"package": "ksmbd"})})
)
# A directory a client makes in the share.
MADE = "made"
# A file copied into the share, larger than one of SMB's writes, and an
# option of the router's configuration that changes nothing it does.
COPIED = "copied"
CONTENT = b"orbyt" * (2 << 20)
NOTES = "system.@system[0].notes"
# Mount points within one another, in fstab but mounted by the test
# alone (tmpfs).
OUTER = scratch("outer")
INNER = f"{OUTER}/inner"
NESTED_SHARE = "nested"
KSMBD_CONF = "/var/etc/ksmbd/ksmbd.conf"
# Where ksmbd.mountd keeps its PID.
LOCK = "/var/run/ksmbd.lock"
# Discovery announcer instance run by the SMB service on the LAN under
# its dedicated unprivileged user.
ANNOUNCER = "orbyt-discovery"
ANNOUNCER_INSTANCE = "discovery_lan"
# The LAN's bridge, which netifd makes anew under another index.
BRIDGE_INDEX = "/sys/class/net/br-lan/ifindex"
# The port Apple devices find the shares at.
SMB_PORT = 445


def _smbclient(client: Netns, *args: str) -> tuple[int, str]:
    """Run smbclient in ``client``; return its status and output.

    It runs with its defaults and no smb.conf.
    """
    result = process.result(
        *client.argv("smbclient", "--configfile=/dev/null", *args), timeout=smb.TIMEOUT
    )
    return result.returncode, result.stdout + result.stderr


def _wait_stopped(router: Router) -> None:
    """Wait until the SMB service no longer runs."""
    smb.wait(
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
        timeout=smb.TIMEOUT,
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
    smb.wait(
        router,
        lambda: _list(sharing.client(), ROUTER_ADDRESS, smb_user)[0] == 0,
        timeout=smb.TIMEOUT,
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
        timeout=smb.TIMEOUT,
        what="the shares back",
    )


@spec(CAPABILITY, "Shares follow a disk that drops out", "Data disk gone for a moment")
def test_a_client_writes_to_the_disk_that_was_gone_for_a_moment(
    sharing: Online, smb_user: tuple[str, str], data_disk: Disk
) -> None:
    router = sharing.router
    share = (f"//{ROUTER_ADDRESS}/{SHARE}", f"--user={smb_user[0]}%{smb_user[1]}")
    # A client that stays connected holds the server to the mount there
    # was.
    connected = sharing.client().spawn(
        "smbclient", "--configfile=/dev/null", *share, stdin=subprocess.PIPE
    )
    try:
        smb.wait(
            router,
            lambda: router.run("ss -Htn state established 'sport = :445'") != "",
            what="the client connected",
        )
        interrupt(router, data_disk)
        wait_mounted(router)
        smb.wait_queue_empty(router)
        smb.wait(
            router,
            lambda: (
                _smbclient(sharing.client(), *share, f"--command=mkdir {MADE}")[0] == 0
            ),
            what="a directory made in the share",
        )
        assert router.returncode(f"[ -d {smb.DIRECTORY}/{MADE} ]") == 0
    finally:
        connected.kill()
        connected.wait()
        router.run(f"rm -rf {smb.DIRECTORY}/{MADE}")


@spec(
    CAPABILITY,
    "Sessions that outlast a reload",
    "A copy through a change of the router's configuration",
)
def test_a_copy_goes_on_through_a_change_of_the_configuration(
    sharing: Online, smb_user: tuple[str, str]
) -> None:
    router = sharing.router
    copied = f"{smb.DIRECTORY}/{COPIED}"
    # "-" is smbclient's standard input: the copy waits for the test.
    copy = sharing.client().spawn(
        "smbclient",
        "--configfile=/dev/null",
        f"//{ROUTER_ADDRESS}/{SHARE}",
        f"--user={smb_user[0]}%{smb_user[1]}",
        f"--command=put - {COPIED}",
        stdin=subprocess.PIPE,
    )
    try:
        smb.wait(
            router,
            lambda: router.returncode(f"[ -e {copied} ]") == 0,
            what="the copy begun",
        )
        router.run(f"uci set {NOTES}=changed && uci commit system && reload_config")
        smb.wait_queue_empty(router)
        copy.communicate(CONTENT, timeout=smb.TIMEOUT)
        assert copy.returncode == 0
        assert router.run(f"wc -c <{copied}").strip() == str(len(CONTENT))
    finally:
        copy.kill()
        copy.wait()
        router.run(
            f"rm -f {copied}; uci -q delete {NOTES}; uci commit system && reload_config"
        )


@spec(CAPABILITY, "No other process taken for the server", "Its PID another process's")
def test_another_process_with_the_server_s_old_pid_is_left_alone(
    sharing: Online, smb_user: tuple[str, str]
) -> None:
    router = sharing.router
    router.run("/etc/init.d/ksmbd stop")
    _wait_stopped(router)
    # The server left its PID behind, and the kernel gave it out again.
    bystander = router.run("sleep 600 </dev/null >/dev/null 2>&1 & echo $!")
    try:
        router.run(f"echo {bystander} >{LOCK}")
        router.run(f"ksmbd.adduser -u -p {smb_user[1]} {smb_user[0]}")
        assert router.returncode(f"kill -0 {bystander}") == 0
        router.run("/etc/init.d/ksmbd start")
        smb.wait(
            router,
            lambda: _list(sharing.client(), ROUTER_ADDRESS, smb_user)[0] == 0,
            what="the shares back",
        )
        assert router.returncode(f"kill -0 {bystander}") == 0
        assert router.run(f"cat {LOCK}") in router.run("pidof ksmbd.mountd").split()
    finally:
        router.run(f"kill {bystander} || true; /etc/init.d/ksmbd start")


def _is_offered(router: Router, share: str) -> bool:
    """Return whether a reloaded ksmbd offers ``share``."""
    router.run("/etc/init.d/ksmbd reload")
    return f"[{share}]" in router.run(f"cat {KSMBD_CONF}").splitlines()


@spec(CAPABILITY, "Shares on the data disk", "Share within a disk within another")
def test_a_share_within_nested_mount_points_waits_for_both(sharing: Online) -> None:
    router = sharing.router
    sections: list[str] = []
    try:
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
        assert not _is_offered(router, NESTED_SHARE)
        # Both mounted, it is offered.
        router.run(f"mount -t tmpfs inner {INNER} && mkdir -p {INNER}/share")
        assert _is_offered(router, NESTED_SHARE)
    finally:
        router.run(
            f"umount {INNER} 2>/dev/null; umount {OUTER} 2>/dev/null;"
            + "".join(f" uci -q delete {section};" for section in sections)
            + " uci commit fstab && uci commit ksmbd && /etc/init.d/ksmbd reload"
        )


def _host(router: Router) -> str:
    """Return the name the router announces: its host name's."""
    return router.run("cat /proc/sys/kernel/hostname").split(".")[0]


def _computer(router: Router) -> str:
    """Return the computer WS-Discovery's metadata names the router."""
    workgroup = router.run("uci -q get ksmbd.@globals[0].workgroup")
    return f"{_host(router)}/Workgroup:{workgroup}"


@spec(CAPABILITY, "The router announced with its shares", "Found by Windows")
def test_windows_finds_the_router(sharing: Online) -> None:
    router = sharing.router
    (endpoint,) = smb.windows_finds(sharing.client())
    assert endpoint["computer"] == _computer(router), endpoint
    # Its metadata at the router's LAN address.
    xaddrs = cast("list[str]", endpoint["xaddrs"])
    assert [urllib.parse.urlsplit(xaddr).hostname for xaddr in xaddrs] == [
        ROUTER_ADDRESS
    ]


@spec(CAPABILITY, "The router announced with its shares", "Found by Apple devices")
def test_apple_devices_find_the_router(sharing: Online) -> None:
    client, host = sharing.client(), _host(sharing.router)
    service = f"{host}.{smb.APPLE_SERVICE}"
    assert smb.apple_finds(client) == {ROUTER_ADDRESS: [service]}
    assert smb.apple_finds(client, service, "SRV") == {
        ROUTER_ADDRESS: [f"{host}.local:{SMB_PORT}"]
    }
    assert smb.apple_finds(client, f"{host}.local", "A") == {
        ROUTER_ADDRESS: [ROUTER_ADDRESS]
    }


@spec(
    CAPABILITY,
    "The router announced with its shares",
    "Nothing announced without the shares",
)
def test_nothing_is_announced_without_the_shares(
    sharing: Online, data_disk: Disk
) -> None:
    router, client = sharing.router, sharing.client()
    assert smb.windows_finds(client)
    announce(router, data_disk, "remove")
    try:
        _wait_stopped(router)
        smb.wait(
            router,
            lambda: ANNOUNCER_INSTANCE not in router.pids(smb.SERVICE),
            timeout=STOP_TIMEOUT,
            what="the announcer stopped",
        )
        assert smb.windows_finds(client) == []
        assert smb.apple_finds(client) == {}
    finally:
        announce(router, data_disk, "add")
        wait_mounted(router)
    smb.wait(
        router,
        lambda: smb.windows_finds(client),
        timeout=smb.TIMEOUT,
        what="the router announced again",
    )


@spec(
    CAPABILITY,
    "The announcer without privileges",
    "Inspect the announcer's privileges",
)
def test_the_announcer_runs_without_privileges(sharing: Online) -> None:
    router = sharing.router
    jail = router.pids(smb.SERVICE)[ANNOUNCER_INSTANCE]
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


@spec(CAPABILITY, "An announcement that lasts", "The LAN's bridge made anew")
def test_the_router_is_found_on_a_bridge_made_anew(sharing: Online) -> None:
    router, client = sharing.router, sharing.client()
    assert smb.windows_finds(client)
    bridge = router.run(f"cat {BRIDGE_INDEX}")
    # Down and up at once, as a restart of the network does: the
    # service's reload finds the addresses it had.
    router.detach("ifdown lan; ifup lan")
    smb.wait(
        router,
        lambda: router.try_run(f"cat {BRIDGE_INDEX}") not in {None, bridge},
        timeout=smb.TIMEOUT,
        what="the bridge made anew",
    )
    smb.wait(
        router,
        lambda: smb.windows_finds(client) and smb.apple_finds(client),
        timeout=smb.TIMEOUT,
        what="the router found on its new bridge",
    )
