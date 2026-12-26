"""firmware/base-system: what the image's base system provides.

LAN address, LuCI, shells, zram and what the image leaves out, and
every service started again when it ends and through a signal, and run
as it was last configured.
"""

import re
import time
from http import HTTPStatus
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.ab import UPGRADE_TIMEOUT
from orbyt_tests.device.procd import delete_service, set_service
from orbyt_tests.device.state import (
    ADDRESSES,
    PROCESSES,
    WILDCARDS,
    bus_objects,
    parse_devices,
    parse_parents,
    placed,
    process_tree,
    sockets,
)
from orbyt_tests.model.image import DEFAULT_HOSTNAME
from orbyt_tests.model.poll import holds, until
from orbyt_tests.sandbox.oci import extract_root
from orbyt_tests.sandbox.topology import ROUTER_ADDRESS
from orbyt_tests.services.proxy import BACKEND

if TYPE_CHECKING:
    from collections.abc import Collection
    from pathlib import Path

    import pytest

    from orbyt_tests.device.procd import Instance
    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.services.online import Online

CAPABILITY = "firmware/base-system"
EXCLUDED_PACKAGES = (
    "urngd",
    "opkg",
    "shortcut-fe",
    "natflow",
    "lrng",
    "libpcre",
    "upx",
    "nginx",
    "uwsgi",
)
# The interfaces an LRNG kernel adds, and the standard one beside them.
LRNG_INTERFACES = ("/proc/lrng_type", "/proc/sys/kernel/random/lrng_type")
RANDOM_CONTROL = "/proc/sys/kernel/random/boot_id"
# Where the image keeps executables and libraries, and the mark of one
# UPX packed.
EXECUTABLE_DIRS = ("bin", "sbin", "usr/bin", "usr/sbin", "lib", "usr/lib")
UPX_MAGIC = b"UPX!"
# Every ucode file of the root filesystem compiled by the image's ucode,
# as ucode loads it: a template (*.ut, fw4's templates, a file that
# starts with a template block or whose interpreter line asks for one)
# as a template, a module (an export at its top level) as a module, any
# other *.uc file and every executable whose interpreter line names
# ucode as a script. Only the first line of an executable is read:
# reading them whole takes minutes under emulation. A line per file: "ok
# <path>", or "failed <path>: <the error>".
UCODE_CHECK = r"""
{
    find / -xdev -type f \( -name '*.uc' -o -name '*.ut' \)
    find / -xdev -type f -perm -u+x \
        -exec awk 'FNR == 1 { if (/^#!.*ucode/) print FILENAME; nextfile }' {} +
} | sort -u | while read -r file; do
    compile=-c mode=-R
    case "$file" in */templates/*.uc | *.ut) mode=-T ;; esac
    case "$(head -n 1 "$file")" in '{%'* | '#!'*ucode*-T*) mode=-T ;; esac
    [ "$mode" = -R ] && grep -q '^export ' "$file" && compile=-cmodule
    if error=$(ucode "$compile" "$mode" -o /dev/null "$file" 2>&1); then
        echo "ok $file"
    else
        echo "failed $file: $(echo "$error" | head -n 1)"
    fi
done
"""
# One file of each kind, so that a check that finds no files fails: a
# template, one that starts with a template block, a module and a script
# by its interpreter line.
UCODE_KINDS = frozenset(
    {
        "/usr/share/firewall4/templates/ruleset.uc",
        "/usr/share/ucode/node-exporter/metrics.uc",
        "/usr/share/ucode/orbyt/ab.uc",
        "/usr/libexec/orbyt-sync/fetch",
    }
)

# The instances the test kills not, each with why (general-tests D4):
# the bus, and the one-shots, which end by design and are not started
# again. Any other instance runs for good, and procd respawns it.
NOT_KILLED = frozendict(
    {
        "ubus/instance1": (
            "its clients connect to the bus once: killed, rpcd's and dnsmasq's"
            " objects stay off it until they restart"
        ),
        "orbyt-containers/serve": "the Pods' start, which ends once all are up",
        "orbyt-healthcheck/instance1": "the trial's health check, which ends decided",
        "orbyt-sync/instance1": "the sync of the releases, which ends synced",
        "orbyt-trial/instance1": "the trial's deadline, which ends with the trial",
        "urandom_seed/urandom_seed": "the seed of the random pool, written once",
    }
)
# How long procd may take to run a killed instance again and the service
# to listen and offer its objects again: within 21 s on the emulated
# R4S, under TCG.
RESPAWN_TIMEOUT = 120
# How long an instance keeps its process, with no command of its own
# service's triggers queued, before the test kills it. What an earlier
# kill set off runs on after that instance is back: netifd's interfaces
# come up again, and their events start nlbwmon and the metrics exporter
# again, between the test's reading of a process and its kill (main's
# run 49487678307). Other services' commands do not count:
# packet_steering and sysntpd reload on every interface event, which
# kept procd's queue busy past RESPAWN_TIMEOUT on the emulated R6S while
# cron held still (main's runs 50076636842 and 50305118942).
SETTLED = 5
# How often the test starts dnsmasq, and how many signals each start
# gets, one after another, while ujail sets up its jail.
SIGNALLED_STARTS = 6
SIGNALS = 20
# The signal an init script's reload sends, SIGHUP, which is procd's
# default.
SIGNAL_DNSMASQ = """ubus call service signal '{"name": "dnsmasq"}'"""
# The service of the tests' own, which procd starts again a second after
# it ends, so many times until it gives it up.
PROBE = "orbyt-tests-probe"
PROBE_RETRIES = 2
# How long an unchanged service keeps its process.
UNCHANGED = 5
# A jail that starts while ubusd holds still, and gets a signal once
# ujail waits for ubusd's first word, in read(), AArch64's call 63. Its
# program prints a word.
WAITING_JAIL = f"""
bus=$(pidof ubusd)
trap 'kill -CONT $bus' EXIT
kill -STOP $bus
ujail -n {PROBE} -l -- /bin/echo ran &
jail=$!
while kill -0 $jail && ! grep -q '^63 ' /proc/$jail/syscall; do sleep 1; done
kill -HUP $jail
kill -CONT $bus
wait $jail
"""


def _report(output: str) -> str:
    """Return the value of the ``@@ <value>`` line a script echoed."""
    match = re.search(r"^@@ (.*?)\s*$", output, re.MULTILINE)
    assert match is not None, output
    return str(match.group(1))


def _installed(router: Router, *names: str) -> set[str]:
    """Return which of ``names`` are installed.

    A name also counts as installed as ``<name>-*`` or ``kmod-<name>``.
    """
    installed = router.run("apk info").split()
    return {
        package
        for package in installed
        for name in names
        if package in {name, f"kmod-{name}"} or package.startswith(f"{name}-")
    }


@spec(CAPABILITY, "Default LAN address", "Fresh install")
def test_default_lan_address(router: Router) -> None:
    assert f"inet {ROUTER_ADDRESS}/24 " in router.run("ip -4 addr show dev br-lan")


@spec(CAPABILITY, "Default LAN address", "Enter failsafe mode")
def test_failsafe_mode_keeps_the_lan_address(router: Router) -> None:
    router.reboot_into_failsafe()
    assert router.returncode("[ -e /tmp/.failsafe ]") == 0
    assert f"inet {ROUTER_ADDRESS}/" in router.run("ip -4 addr")


@spec(CAPABILITY, "Default LAN address", "Config-preserving upgrade")
def test_upgrade_keeps_the_lan_address(router: Router, upgrade_image: Path) -> None:
    router.run("uci set network.lan.ipaddr=10.0.0.3/24 && uci commit network")
    # The zram defaults are only filled in while unset (uci-defaults),
    # so an administrator's value survives the upgrade as well.
    router.run("uci set system.@system[0].zram_size_mb=512 && uci commit system")
    previous_boot = router.boot_id()
    router.start_upgrade(upgrade_image)
    with router.moved_to("10.0.0.3"):
        router.wait_rebooted(previous_boot, timeout=UPGRADE_TIMEOUT)
        assert router.run("uci get network.lan.ipaddr") == "10.0.0.3/24"
        assert "inet 10.0.0.3/24 " in router.run("ip -4 addr show dev br-lan")
        assert router.run("uci get system.@system[0].zram_size_mb") == "512"


@spec(CAPABILITY, "The image's name", "A fresh install's name")
def test_a_fresh_install_is_named_orbyt(router: Router) -> None:
    assert router.run("uci get system.@system[0].hostname") == DEFAULT_HOSTNAME
    assert router.run("cat /proc/sys/kernel/hostname") == DEFAULT_HOSTNAME
    # The SMB server's description, which Windows shows by the share.
    assert router.run("uci get ksmbd.@globals[0].description") == "Orbyt"
    assert 'NAME="Orbyt"' in router.run("cat /etc/os-release").splitlines()
    assert "DISTRIB_ID='Orbyt'" in router.run("cat /etc/openwrt_release").splitlines()
    assert "Orbyt" in router.run("cat /etc/banner")
    assert "OpenWrt" not in router.run("cat /etc/banner")


@spec(CAPABILITY, "Web management interface", "Open the management interface")
def test_luci_in_simplified_chinese(router: Router) -> None:
    # LuCI keeps lang 'auto' and follows the browser; without a session
    # it answers with its login page and 403 (login required).
    status, page = router.http(
        "/cgi-bin/luci/", headers={"Accept-Language": "zh-CN,zh;q=0.9"}
    )
    assert status in {HTTPStatus.OK, HTTPStatus.FORBIDDEN}
    assert "/luci-static/" in page
    assert re.search(r'<html[^>]*\blang="zh-(cn|hans)"', page, re.IGNORECASE), page[
        :300
    ]
    assert "uhttpd" in router.run("ss -Hltnp 'sport = :80'")


@spec(CAPABILITY, "Web management interface", "No nginx or uwsgi")
def test_no_nginx_or_uwsgi(router: Router) -> None:
    assert _installed(router, "nginx", "uwsgi") == set()


@spec(CAPABILITY, "Interactive shell", "Interactive SSH login")
def test_interactive_login_is_zsh_with_plugins(router: Router) -> None:
    output = router.login(
        'echo "@@ $(readlink /proc/$$/exe) '
        '${+functions[_zsh_autosuggest_start]} ${+functions[_zsh_highlight]}"\nexit\n'
    )
    assert _report(output) == "/usr/bin/zsh 1 1"


@spec(CAPABILITY, "Interactive shell", "Non-interactive command")
def test_remote_command_runs_in_ash(router: Router) -> None:
    assert router.run("readlink /proc/$$/exe") == "/bin/busybox"
    assert router.run('echo "${ZSH_VERSION:-none}"') == "none"


@spec(CAPABILITY, "Interactive shell", "zsh unavailable")
def test_login_stays_in_ash_without_zsh(router: Router) -> None:
    router.run("chmod -x /usr/bin/zsh")
    try:
        output = router.login('echo "@@ $(readlink /proc/$$/exe)"\nexit\n')
    finally:
        router.run("chmod +x /usr/bin/zsh")
    assert _report(output) == "/bin/busybox"


@spec(CAPABILITY, "Interactive shell", "Enter bash manually")
def test_bash_login_stays_in_bash(router: Router) -> None:
    output = router.login('bash -l\necho "@@ $(readlink /proc/$$/exe)"\nexit\nexit\n')
    assert _report(output) == "/bin/bash"


@spec(CAPABILITY, "Compressed memory swap", "Check swap device")
def test_swap_is_compressed_in_memory(router: Router) -> None:
    swaps = router.run("cat /proc/swaps")
    assert re.search(r"^/dev/zram0\s+partition\s+1048572\s", swaps, re.MULTILINE), swaps
    assert "[zstd]" in router.run("cat /sys/block/zram0/comp_algorithm")


@spec(CAPABILITY, "No preset password", "Check shadow file")
def test_no_preset_root_password(router: Router) -> None:
    # /rom holds the image as shipped, whatever the administrator set
    # since.
    assert router.run("awk -F: '$1 == \"root\" { print $2 }' /rom/etc/shadow") == ""


@spec(CAPABILITY, "Excluded components", "Check installed packages and executables")
def test_the_excluded_components_are_absent(
    router: Router, emulation_dir: Path, tmp_path: Path
) -> None:
    assert _installed(router, *EXCLUDED_PACKAGES) == set()
    # Each of LRNG's interfaces on its own; the standard one beside them
    # is there.
    assert router.returncode(f"[ -e {RANDOM_CONTROL} ]") == 0
    for interface in LRNG_INTERFACES:
        assert router.returncode(f"[ -e {interface} ]") != 0, interface
    # The image's executables and libraries, read from its root
    # filesystem here: grepping them on the emulated router outlasts any
    # timeout under TCG.
    root = extract_root(emulation_dir / "disk.raw", tmp_path / "root")
    packed = [
        str(path.relative_to(root))
        for directory in EXECUTABLE_DIRS
        for path in (root / directory).rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and path.stat().st_mode & 0o100
        and UPX_MAGIC in path.read_bytes()
    ]
    assert packed == []
    # Nothing keeps opkg's directory: the firmware keys are usign's
    # (/etc/usign/keys).
    assert not (root / "etc" / "opkg").exists()


@spec(
    CAPABILITY, "The image's ucode programs compile", "Compile the image's ucode files"
)
def test_every_ucode_file_compiles(router: Router) -> None:
    results = router.run(UCODE_CHECK, timeout=300).splitlines()
    failed = [line for line in results if not line.startswith("ok ")]
    assert not failed, "\n".join(failed)
    assert {line.removeprefix("ok ") for line in results} >= UCODE_KINDS


def _daemons(router: Router, instance: Instance) -> list[int]:
    """Return the processes that are ``instance``'s daemon.

    That is its process, or for a jailed instance ujail's children.
    """
    assert instance.pid is not None
    if not instance.jailed:
        return [instance.pid]
    parents = parse_parents(router.run(PROCESSES))
    return sorted(pid for pid, parent in parents.items() if parent == instance.pid)


def _listening(router: Router, pids: Collection[int] | None = None) -> frozenset[str]:
    """Return the listening sockets, by their addresses' devices.

    Only those of ``pids``, when given, and of those only the ones on
    every address or on an address a device holds. A device made again
    has another link-local address, as podman's bridge and a Pod's veth
    have when the Pod starts again: the device is what stays. A socket
    on an address that went with its device, as the proxy's own goes
    while the proxy starts again, listens on nothing, and no daemon
    started again can bind it (general-tests D1, D4).
    """
    devices = parse_devices(router.run(ADDRESSES))
    return frozenset(
        placed(socket, devices)
        for socket in sockets(router)
        if (pids is None or socket.pid in pids)
        and (socket.address in WILDCARDS or socket.address in devices)
    )


def _missing(
    router: Router, listening: frozenset[str], objects: frozenset[str]
) -> list[str]:
    """Return which sockets of ``listening`` and ``objects`` are gone.

    While the router does not answer, as when the harness's connection
    goes with the LAN while netifd starts again, that is all it says.
    """
    if router.try_run(":") is None:
        return ["(no answer)"]
    return sorted(listening - _listening(router)) + sorted(
        objects - bus_objects(router)
    )


@spec(
    CAPABILITY,
    "Every service started again when it ends",
    "A service signalled while it starts",
)
def test_a_service_signalled_while_it_starts_serves(router: Router) -> None:
    (instance,) = router.instances("dnsmasq").values()
    assert instance.pid is not None
    assert instance.jailed
    listening = _listening(router, process_tree(router, instance.pid))
    assert listening
    objects = bus_objects(router)
    for start in range(1, SIGNALLED_STARTS + 1):
        router.run(
            "/etc/init.d/dnsmasq restart;"
            f" for i in $(seq {SIGNALS}); do {SIGNAL_DNSMASQ}; done; true"
        )
        until(
            lambda: not _missing(router, listening, objects),
            timeout=RESPAWN_TIMEOUT,
            every=2,
            what=f"dnsmasq serving after signalled start {start}",
            notes=lambda: [
                f"procd holds: {router.instances('dnsmasq')}",
                f"gone: {' '.join(_missing(router, listening, objects))}",
                router.run("ps w | grep -e ujail -e dnsmasq"),
            ],
        )


@spec(
    CAPABILITY,
    "Every service started again when it ends",
    "A jail signalled while it waits for the message bus",
)
def test_a_jail_signalled_while_it_waits_for_the_bus_runs(router: Router) -> None:
    assert "ran" in router.run(WAITING_JAIL).splitlines()


def _probe(command: str, value: str = "") -> JSONObject:
    """Return a service running ``command``, $VALUE being ``value``."""
    instance = {
        "command": ["/bin/sh", "-c", command],
        "env": {"VALUE": value},
        "respawn": ["3600", "1", str(PROBE_RETRIES)],
    }
    return {"name": PROBE, "instances": {PROBE: instance}}


def _runs_with(router: Router, value: str) -> int | None:
    """Return the probe's process while it runs with ``value``."""
    pid = router.pids(PROBE).get(PROBE)
    if pid is None:
        return None
    environment = router.try_run(f"tr '\\0' '\\n' </proc/{pid}/environ") or ""
    return pid if f"VALUE={value}" in environment.splitlines() else None


@spec(
    CAPABILITY,
    "A service runs as it was last configured",
    "A change of a value's last character",
)
def test_a_service_runs_as_last_configured(router: Router) -> None:
    command = "exec sleep 3600"
    try:
        set_service(router, _probe(command, "port 8071"))
        first = until(
            lambda: _runs_with(router, "port 8071"),
            timeout=RESPAWN_TIMEOUT,
            what="the probe's process",
        )
        set_service(router, _probe(command, "port 8071"))
        holds(
            lambda: _runs_with(router, "port 8071") == first,
            during=UNCHANGED,
            what="the unchanged probe's process",
        )
        set_service(router, _probe(command, "port 8072"))
        until(
            lambda: _runs_with(router, "port 8072"),
            timeout=RESPAWN_TIMEOUT,
            what="the probe's process with the new value",
        )
    finally:
        delete_service(router, PROBE)


def _crashes(router: Router) -> int | None:
    """Return the probe's crashes once procd has given it up."""
    probe = router.instances(PROBE)[PROBE]
    return None if probe.respawning else probe.respawns


@spec(
    CAPABILITY,
    "A service runs as it was last configured",
    "A service started again after its crashes",
)
def test_a_service_started_again_has_every_retry(router: Router) -> None:
    try:
        for _ in range(2):
            set_service(router, _probe("exit 1"))
            crashes = until(
                lambda: _crashes(router),
                timeout=RESPAWN_TIMEOUT,
                what="the crashing probe given up",
            )
            assert crashes == PROBE_RETRIES + 1
    finally:
        delete_service(router, PROBE)


def _running(router: Router, name: str) -> tuple[int, tuple[int, ...]] | None:
    """Return instance ``name``'s process and daemons, while both run.

    A jailed instance's daemon is ujail's child, which ujail starts
    after it starts itself.
    """
    service, _, instance = name.partition("/")
    held = router.instances(service).get(instance)
    if held is None or held.pid is None:
        return None
    daemons = tuple(_daemons(router, held))
    return (held.pid, daemons) if daemons else None


def _killed(
    router: Router, name: str
) -> tuple[int, frozenset[str], frozenset[str]] | None:
    """Kill instance ``name``'s daemon with SIGKILL once it holds still.

    That is once its process and daemons stayed the same for SETTLED s
    with no command of its service's triggers queued in procd. Return
    the process killed and what listened and was on the bus before; None
    when procd ran the instance again meanwhile, its kill finding a
    process gone, for a reading anew.
    """
    script = f"/etc/init.d/{name.partition('/')[0]}"
    if router.triggered(script) or (before := _running(router, name)) is None:
        return None
    time.sleep(SETTLED)
    if router.triggered(script) or _running(router, name) != before:
        return None
    pid, daemons = before
    listening = _listening(router, process_tree(router, pid))
    objects = bus_objects(router)
    if router.returncode(f"kill -KILL {' '.join(map(str, daemons))}") != 0:
        return None
    return pid, listening, objects


def _kill(router: Router, name: str) -> None:
    """Kill instance ``name``'s daemon with SIGKILL; wait for it back.

    Back is: procd runs the instance with another process, every socket
    its processes listened on listens again, and every object the bus
    offered is offered again.
    """
    service, _, instance = name.partition("/")
    held = router.instances(service).get(instance)
    assert held is not None, f"procd no longer holds {name}"
    assert held.respawning, f"procd would not start {name} again: it asks no respawn"
    old, listening, objects = until(
        lambda: _killed(router, name),
        timeout=RESPAWN_TIMEOUT,
        what=f"{name} holding still, then killed",
        notes=lambda: [
            f"procd holds: {router.instances(service).get(instance)}",
            f"procd's trigger commands: {router.trigger_commands()}",
        ],
    )

    def is_back() -> bool:
        if _missing(router, listening, objects):
            return False
        current = router.instances(service).get(instance)
        return current is not None and current.pid not in {None, old}

    until(
        is_back,
        timeout=RESPAWN_TIMEOUT,
        every=2,
        what=f"{name} run again, listening and on the bus as before",
        notes=lambda: [
            f"procd holds: {router.instances(service).get(instance)}",
            f"gone: {' '.join(_missing(router, listening, objects))}",
        ],
    )


@spec(
    CAPABILITY,
    "Every service started again when it ends",
    "Every running service killed",
)
def test_every_service_is_started_again_when_killed(
    app_pod: Online, proxy: Online, subtests: pytest.Subtests
) -> None:
    del proxy  # it runs, as on a router in use
    router = app_pod.router
    running = [
        f"{service}/{name}"
        for service, instances in router.services().items()
        for name, instance in instances.items()
        if instance.pid is not None
    ]
    # The router runs what a router in use runs: the proxy and the
    # shares, whatever their init scripts name their instances, and the
    # log on the data disk among them.
    services = {name.partition("/")[0] for name in running}
    assert {BACKEND.name, "ksmbd"} <= services, running
    assert "log/logfile" in running, running
    for name in running:
        if name not in NOT_KILLED:
            with subtests.test(instance=name):
                _kill(router, name)
