"""The traffic accounting, nlbwmon, on the router.

What it has counted for each address, read the way LuCI's page reads
it, the daemon as procd runs it, and a LAN client's transfers of a set
size against the emulated internet: iperf3's for what the router
forwards, netprobe's download for what the transparent proxy takes, and
its flows for many connections at once.
"""

import json
import time
from dataclasses import dataclass
from ipaddress import ip_address, ip_interface
from itertools import pairwise
from typing import TYPE_CHECKING, cast

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import IPERF_PORTS

if TYPE_CHECKING:
    from collections.abc import Sequence

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.net import Netns

SERVICE = "nlbwmon"
# Where the image keeps the database.
DIRECTORY = "/etc/nlbwmon"
# What LuCI's pages read their data and write the database with.
ACTION = "/usr/libexec/nlbwmon-action"
COUNTS = f"{ACTION} download -g family,mac,ip"
COMMIT = f"{ACTION} commit"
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
# The largest share of a transfer's size that other traffic may come to.
ELSE = 0.5
# New connections a second, few enough that the emulated router loses no
# packet, the payload of each one's datagram, and what its IP and UDP
# headers add, by the version of IP.
NEW_CONNECTIONS = 50
DATAGRAM = 1000
DATAGRAM_HEADERS = {4: 28, 6: 48}


@dataclass(frozen=True, slots=True)
class Count:
    """The bytes counted for an address: what it received and sent."""

    received: int = 0
    sent: int = 0

    def since(self, before: Count) -> Count:
        """Return what was counted on top of ``before``."""
        return Count(self.received - before.received, self.sent - before.sent)


@dataclass(frozen=True, slots=True)
class Transfer:
    """What an iperf3 test's sender wrote and its receiver read.

    The receiver stops reading when the test ends, while the sender's
    last writes may still be on their way: in an upload, the client's
    queue to the router. What the router forwarded lies between the
    two, and a count of it, taken while the last of it still crosses,
    may too.
    """

    sent: int
    received: int

    def holds(self, counted: int) -> bool:
        """Return whether a count is this transfer and its headers."""
        return self.received <= counted <= self.sent * (1 + HEADERS)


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


def daemon(router: Router) -> tuple[int, tuple[str, ...]] | None:
    """Return the running daemon's process id and command, if any."""
    for instance in router.instances(SERVICE).values():
        if instance.pid is not None:
            return instance.pid, instance.command
    return None


def wait_running(router: Router, *, old: int = 0) -> tuple[int, tuple[str, ...]]:
    """Wait for a daemon other than ``old`` that answers its client."""

    def answering() -> tuple[int, tuple[str, ...]] | None:
        found = daemon(router)
        if found is None or found[0] == old:
            return None
        return found if router.returncode(f"{COUNTS} >/dev/null 2>&1") == 0 else None

    return until(answering, timeout=RUNNING_TIMEOUT, what="the accounting running")


def subnets(command: Sequence[str]) -> set[str]:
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
) -> Transfer:
    """Move ``size`` bytes between ``client`` and ``target``.

    The client's end is its address ``source``. Return what iperf3's
    two ends counted.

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
    end = json.loads(done)["end"]
    return Transfer(
        sent=cast("int", end["sum_sent"]["bytes"]),
        received=cast("int", end["sum_received"]["bytes"]),
    )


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


def connect(client: Netns, target: str, source: str, *, connections: int) -> int:
    """Open UDP ``connections`` from ``client`` to ``target``.

    Each is one datagram from the client's address ``source``. Return
    the bytes of their packets, headers included, as the router counts
    them.
    """
    seconds = connections / NEW_CONNECTIONS
    seen = client.probe(
        *("flows", target, "--bind", source, "--size", str(DATAGRAM)),
        *("--rate", str(NEW_CONNECTIONS), "--seconds", str(seconds)),
        timeout=TRANSFER_TIMEOUT,
    )
    packet = DATAGRAM + DATAGRAM_HEADERS[ip_address(source).version]
    return cast("int", seen["sent"]) * packet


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
