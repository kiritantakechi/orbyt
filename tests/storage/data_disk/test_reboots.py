"""TEMPORARY, not to be merged: the first reboot with the Pod, until dnsmasq ends.

The workflow runs many copies of this module: each takes the router from its
snapshot, dials in, declares the Pod and reboots once, as the two modules did
that lost the LAN (storage's ``rebooted``, containers' boot test).
"""

import os
import time
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.poll import until
from orbyt_tests.services import app, dependents
from orbyt_tests.services.online import lan_addresses
from orbyt_tests.services.report import datapath_state

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

# When no copy starts any more, in seconds since the epoch.
END = float(os.environ.get("REBOOTS_END", "inf"))
WATCH = 30
# Each process of dnsmasq's: its state, where it waits, its files, and 16 KiB
# of its stack, whose words name the functions it is in.
PROCESS = r"""
for pid in $(pgrep -f '[d]nsmasq'); do
  echo "=== $pid $(tr '\0' ' ' </proc/$pid/cmdline)"
  cat /proc/$pid/status /proc/$pid/wchan; echo
  for i in 1 2 3; do cat /proc/$pid/syscall; sleep 1; done
  cat /proc/$pid/stack /proc/$pid/maps
  ls -l /proc/$pid/fd /proc/$pid/ns
  for fd in /proc/$pid/fdinfo/*; do echo "$fd"; cat "$fd"; done
  sp=$(awk '{ print $(NF - 1) }' /proc/$pid/syscall)
  echo "sp $sp"
  dd if=/proc/$pid/mem bs=16 skip=$((sp / 16)) count=1024 2>/dev/null |
    hexdump -v -e '/4 "%08x "'
  echo
done
"""
COMMANDS = (
    "cat /proc/uptime; ps w",
    'ubus call service list \'{"name": "dnsmasq"}\'',
    PROCESS,
    "for p in 1 $(pidof ubusd netifd logd odhcpd aardvark-dns conmon); do"
    ' echo "== $p $(cat /proc/$p/comm)"; cat /proc/$p/syscall /proc/$p/stack; done',
    "for d in /sys/fs/cgroup /sys/fs/cgroup/services/dnsmasq"
    " /sys/fs/cgroup/services/dnsmasq/* /sys/fs/cgroup/aardvark-dns; do"
    ' echo "== $d"; grep -H . $d/cgroup.procs $d/cgroup.events $d/cgroup.freeze; done',
    "netstat -anup; netstat -ltnp; ip addr; ip route; ip -6 route; ip neigh",
    "cat /proc/net/netlink /proc/net/unix",
    "ls -laR /var/etc /var/run/dnsmasq* /tmp/hosts /tmp/dhcp.leases /tmp/resolv.conf*",
    "ls -la /tmp /var/run /var/lock; df; free",
    "cat /var/etc/dnsmasq.conf.*; cat /tmp/resolv.conf*/*",
    "uci show dhcp; uci changes",
    "dmesg | tail -n 80",
    "logread",
)
ANSWERS = "nslookup -timeout=4 -retry=1 localhost"
AFTERWARDS = (
    f"{ANSWERS} 10.0.0.1",
    f"/etc/init.d/dnsmasq reload; sleep 20; {ANSWERS} 127.0.0.1",
    f"/etc/init.d/dnsmasq restart; sleep 20; {ANSWERS} 127.0.0.1",
)


def show(text: str) -> None:
    """Print to the job's log at once."""
    print(text, flush=True)  # noqa: T201


def is_serving(router: Router) -> bool:
    """Return whether dnsmasq answers the router itself."""
    return router.returncode(f"{ANSWERS} 127.0.0.1 >/dev/null 2>&1") == 0


def dump(online: Online) -> None:
    """Print all there is to see of the router, then what mends it."""
    router = online.router
    show("##### dump")
    for command in COMMANDS:
        shown = router.try_run(f"{{ {command}\n}} 2>&1; true", timeout=60)
        show(f"--- {command}\n{shown}")
    show(datapath_state(router, online.isp, online.network))
    for command in AFTERWARDS:
        shown = router.try_run(f"{{ {command}\n}} 2>&1; true", timeout=90)
        show(f"--- {command}\n{shown}")
    show("##### end of dump")


@pytest.fixture(scope="module", autouse=True)
def in_time() -> None:
    """Skip the copy that would not end with the job."""
    if time.time() > END:
        pytest.skip("out of time")


def trouble(online: Online) -> str | None:
    """Return what stopped serving after the reboot, None for a sound one."""
    try:
        online.reboot()
        app.wait_running(online.router)
    except TimeoutError as error:
        return str(error)
    time.sleep(WATCH)
    return None if is_serving(online.router) else "no DNS"


def test_first_reboot(app_pod: Online) -> None:
    """Reboot as storage's ``rebooted`` does, and fail without the LAN."""
    router = app_pod.router
    line = f"before the reboot {time.time_ns()}"
    router.run(f"logger -t data-disk-test {line!r}")
    until(
        lambda: router.returncode(f"grep -qF {line!r} {dependents.LOG}") == 0,
        timeout=30,
        what="the line in the persistent log",
    )
    started = time.monotonic()
    found = trouble(app_pod)
    show(
        f"##### reboot: {found or 'sound'}, {time.monotonic() - started:.0f} s,"
        f" uptime {router.try_run('cat /proc/uptime')},"
        f" {lan_addresses(app_pod.client())}, {os.environ.get('RUNNER_NAME')}"
    )
    if found is None:
        show(router.try_run("logread | grep -v tailscaled | tail -n 400") or "")
        return
    dump(app_pod)
    pytest.fail(found)
