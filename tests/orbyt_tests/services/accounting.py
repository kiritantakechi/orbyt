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
    from collections.abc import Mapping, Sequence

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.net import Netns

SERVICE = "nlbwmon"
# Persistent database directory on the router.
DIRECTORY = "/etc/nlbwmon"
# Helper executable queried by LuCI to read and flush traffic counters.
ACTION = "/usr/libexec/nlbwmon-action"
COUNTS = f"{ACTION} download -g family,mac,ip"
COMMIT = f"{ACTION} commit"
# Active-flow polling interval (package `refresh_interval`); closed TCP
# flows are accounted once conntrack evicts them.
REFRESH = 30
COUNTED_TIMEOUT = 4 * REFRESH
RUNNING_TIMEOUT = 60
TRANSFER_TIMEOUT = 120
# Default transfer payload size in bytes.
SIZE = 8 * 1024 * 1024
# Maximum expected wire-header and control-channel overhead fraction.
HEADERS = 0.08
# Maximum share of transfer size tolerated on other addresses.
ELSE = 0.5
# UDP flow rate, per-datagram payload bytes, and IP+UDP header bytes by
# IP version.
NEW_CONNECTIONS = 50
DATAGRAM = 1000
DATAGRAM_HEADERS = frozendict({4: 28, 6: 48})


@dataclass(frozen=True, slots=True)
class Count:
    """Accounted ingress and egress bytes for one host address."""

    received: int = 0
    sent: int = 0

    def since(self, before: Count) -> Count:
        """Return the byte delta relative to ``before``."""
        return Count(self.received - before.received, self.sent - before.sent)


@dataclass(frozen=True, slots=True)
class Transfer:
    """Sender and receiver byte totals reported by ``iperf3``.

    Because ``iperf3``'s receiver stops reading at test completion while
    in-flight segments remain buffered, forwarded router byte counts lie
    between ``received`` and ``sent * (1 + HEADERS)``.
    """

    sent: int
    received: int

    def holds(self, counted: int) -> bool:
        """Return whether ``counted`` lies within transfer bounds."""
        return self.received <= counted <= self.sent * (1 + HEADERS)


def counts(router: Router) -> dict[str, Count]:
    """Return current accounting totals keyed by IP address."""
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
    """Return the running ``nlbwmon`` PID and argv tuple, or None."""
    for instance in router.instances(SERVICE).values():
        if instance.pid is not None:
            return instance.pid, instance.command
    return None


def wait_running(router: Router, *, old: int = 0) -> tuple[int, tuple[str, ...]]:
    """Wait for an answering ``nlbwmon`` PID other than ``old``."""

    def answering() -> tuple[int, tuple[str, ...]] | None:
        found = daemon(router)
        if found is None or found[0] == old:
            return None
        return found if router.returncode(f"{COUNTS} >/dev/null 2>&1") == 0 else None

    return until(answering, timeout=RUNNING_TIMEOUT, what="the accounting running")


def subnets(command: Sequence[str]) -> set[str]:
    """Return CIDR subnets passed via ``-s`` flags in ``command``."""
    return {
        str(ip_interface(value).network)
        for flag, value in pairwise(command)
        if flag == "-s"
    }


def transfer(
    client: Netns, target: str, source: str, *, download: bool, size: int = SIZE
) -> Transfer:
    """Transfer ``size`` bytes via ``iperf3`` to or from ``target``.

    Binds the client to ``source`` and returns sender/receiver byte
    totals. Suitable only for direct (unproxied) destinations because
    ``iperf3 --server`` handles one connection at a time and stalls on
    pre-warmed proxy pool tunnels.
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
    """Download ``size`` bytes from ``target`` bound to ``source``.

    Uses ``netprobe``'s concurrent bulk TCP server, supporting targets
    routed through transparent proxy connection pools.
    """
    seen = client.probe(
        *("download", target, "--bytes", str(size), "--bind", source),
        timeout=TRANSFER_TIMEOUT,
    )
    return cast("int", seen["bytes"])


def connect(client: Netns, target: str, source: str, *, connections: int) -> int:
    """Send ``connections`` UDP datagrams from ``source`` to ``target``.

    Return the total wire byte count including IP and UDP headers.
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
    router: Router, address: str, before: Mapping[str, Count], *, least: Count
) -> Count:
    """Wait until ``address`` exceeds ``before`` by ``least``."""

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
