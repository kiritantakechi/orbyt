"""The traffic accounting, nlbwmon, on the router.

What it has counted for each address, read the way LuCI's page reads
it, the daemon as procd runs it, and a LAN client's transfers of a set
size against the emulated internet: iperf3's for what the router
forwards, netprobe's download for what the transparent proxy takes.
"""

import json
import time
from dataclasses import dataclass
from ipaddress import ip_interface
from itertools import pairwise
from typing import TYPE_CHECKING, cast

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.net import IPERF_PORTS

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.net import Netns

SERVICE = "nlbwmon"
# Where the image keeps the database, and what marks its first-boot
# defaults as set (95-orbyt-lan-services).
DIRECTORY = "/etc/nlbwmon"
MARKER = "/etc/orbyt-lan-services"
# What LuCI's pages read their data and write the database with.
ACTION = "/usr/libexec/nlbwmon-action"
COUNTS = f"{ACTION} download -g family,mac,ip"
COMMIT = f"{ACTION} commit"
LIST = f'ubus call service list \'{{"name":"{SERVICE}"}}\''
# The daemon reads the counters of connections that are still
# established at this interval (the package's `refresh_interval`); one
# that has ended is counted when the kernel forgets it, which for TCP
# is some seconds after it closed.
REFRESH = 30
COUNTED_TIMEOUT = 4 * REFRESH
RUNNING_TIMEOUT = 60
TRANSFER_TIMEOUT = 120
# The sizes of the tests' transfers.
SIZE = 8 * 1024 * 1024
# What the packets of a transfer may add to its payload: 72 bytes of
# IPv6 and TCP headers on a segment of some 1 400, and iperf3's control
# connection. Twice the payload, or the other direction's, is far off.
HEADERS = 0.08


@dataclass(frozen=True, slots=True)
class Count:
    """The bytes counted for an address: what it received and sent."""

    received: int = 0
    sent: int = 0

    def since(self, before: Count) -> Count:
        """Return what was counted on top of ``before``."""
        return Count(self.received - before.received, self.sent - before.sent)


def counts(router: Router) -> dict[str, Count]:
    """Return the period's counts by address, as LuCI's page reads."""
    shown = json.loads(router.run(COUNTS))
    columns = cast("list[str]", shown["columns"])
    ip, received, sent = (
        columns.index(name) for name in ("ip", "rx_bytes", "tx_bytes")
    )
    found: dict[str, Count] = {}
    for row in cast("list[list[object]]", shown["data"]):
        address = cast("str", row[ip])
        seen = found.get(address, Count())
        found[address] = Count(
            seen.received + cast("int", row[received]),
            seen.sent + cast("int", row[sent]),
        )
    return found


def daemon(router: Router) -> tuple[int, list[str]] | None:
    """Return the running daemon's process id and command, if any."""
    listed = json.loads(router.run(LIST)).get(SERVICE, {}).get("instances", {})
    for instance in cast("dict[str, dict[str, object]]", listed).values():
        if instance.get("running"):
            return cast("int", instance["pid"]), cast("list[str]", instance["command"])
    return None


def wait_running(router: Router, *, old: int = 0) -> tuple[int, list[str]]:
    """Wait for a daemon other than ``old`` that answers its client."""

    def answering() -> tuple[int, list[str]] | None:
        found = daemon(router)
        if found is None or found[0] == old:
            return None
        return found if router.returncode(f"{COUNTS} >/dev/null 2>&1") == 0 else None

    return until(answering, timeout=RUNNING_TIMEOUT, what="the accounting running")


def subnets(command: list[str]) -> set[str]:
    """Return the subnets a daemon's command has it count.

    The init script names one by an address in it and its length.
    """
    return {
        str(ip_interface(value).network)
        for flag, value in pairwise(command)
        if flag == "-s"
    }


def transfer(
    client: Netns, target: str, source: str, *, download: bool, size: int = SIZE
) -> int:
    """Move ``size`` bytes between ``client`` and ``target``.

    The client's end is its address ``source``. Return the bytes iperf3
    counted as received, which is a little more than was asked for: it
    sends whole blocks.

    Not for a target the proxy takes. honk keeps a tunnel ready to a
    destination that two connections went to, as an iperf3 test's two
    do; iperf3's server, which serves one client at a time, waits on
    that silent connection for its next client's first words, and resets
    whoever queued behind it when the tunnel closes.
    """
    done = client.run(
        *("iperf3", "--client", target, "--port", str(IPERF_PORTS[0])),
        *("--bind", source, "--bytes", str(size), "--json"),
        *(("--reverse",) if download else ()),
        timeout=TRANSFER_TIMEOUT,
    )
    return cast("int", json.loads(done)["end"]["sum_received"]["bytes"])


def download(client: Netns, target: str, source: str, *, size: int = SIZE) -> int:
    """Bring ``size`` bytes from ``target`` to ``client``.

    One connection carries them, its client's end the address
    ``source``. Return the bytes that came. The server takes any number
    of connections at once, a proxy's spare ones among them: the
    transfer for a target the proxy takes.
    """
    seen = client.probe(
        *("download", target, "--bytes", str(size), "--bind", source),
        timeout=TRANSFER_TIMEOUT,
    )
    return cast("int", seen["bytes"])


def wait_counted(
    router: Router, address: str, before: dict[str, Count], *, least: Count
) -> Count:
    """Wait until ``address`` has ``least`` more than ``before``.

    Return what it has more then.
    """

    def grown() -> Count | None:
        more = counts(router).get(address, Count()).since(before.get(address, Count()))
        enough = more.received >= least.received and more.sent >= least.sent
        return more if enough else None

    return until(
        grown,
        timeout=COUNTED_TIMEOUT,
        every=5,
        what=f"{least} more counted for {address}",
        notes=lambda: [f"before: {before}", f"now: {counts(router)}"],
    )


def wait_refreshed(since: float) -> None:
    """Wait until the daemon has read the kernel's counters again.

    ``since`` is the monotonic time what should be in them had ended.
    """
    until(
        lambda: time.monotonic() - since > REFRESH + 5,
        timeout=2 * REFRESH,
        every=5,
        what="a refresh of the counters",
    )
