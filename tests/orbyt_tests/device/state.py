"""What the router is, as its configuration leaves it (general-tests).

Its uci options, its enabled init scripts, the instances procd holds and
of those it starts again the ones that run, its listening sockets and
its accounts: the drill compares an upgraded router with a fresh install
of the same release by them (general-tests D1). Its processes, its
sockets and the bus's objects also tell whether a service that was
killed came back (general-tests D4).
"""

import re
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING, override

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from orbyt_tests.device.router import Router

# The ports the kernel chooses for a socket bound to none: a socket on
# one was given its port for this start (dnsmasq's to its servers,
# ntpd's), so it is no port the service listens on.
EPHEMERAL_PORTS = "/proc/sys/net/ipv4/ip_local_port_range"
# Every listening socket with its process: busybox's netstat, wide, so
# that it cuts no IPv6 address.
LISTENING = "netstat -lntupW 2>/dev/null"
# Every address of the router's, one per line with its device.
ADDRESSES = "ip -o addr show"
# One of its lines: the interface's index, its device, its family and
# its address, with the prefix's length or a peer after it.
ADDRESS_LINE = re.compile(r"^\d+:\s+(\S+)\s+inet6?\s+([^/\s]+)", re.MULTILINE)
# The addresses a socket listens on when it listens on every one.
WILDCARDS = frozenset({"0.0.0.0", "::"})  # noqa: S104 # read, not bound
# Each process's stat line, whatever vanishes while it is read: its pid,
# its name in parentheses (which may hold either), then its state and
# its parent's pid.
PROCESSES = "cat /proc/[0-9]*/stat 2>/dev/null; true"
# What stands for a value the first boot generates.
GENERATED_VALUE = "(generated at the first boot)"
# Seconds between two reads of a state that is to have settled, and how
# long it may take: services a push restarted come back within seconds.
SETTLED_INTERVAL = 5
SETTLE_TIMEOUT = 180


@dataclass(frozen=True, slots=True)
class Socket:
    """A listening socket and the process that holds it, if one does.

    The kernel's own servers (ksmbd's) have none.
    """

    protocol: str
    address: str
    port: int
    pid: int | None

    @override
    def __str__(self) -> str:
        """Return the socket as netstat names it, not its process."""
        return f"{self.protocol} {self.address}:{self.port}"


@dataclass(frozen=True, slots=True)
class State:
    """What a configuration leaves of the router, each part as lines."""

    # Every uci option, as `uci show` prints it.
    options: frozenset[str]
    # The init scripts that start at boot, by their /etc/rc.d links.
    enabled: frozenset[str]
    # Every instance procd holds, as service/instance.
    instances: frozenset[str]
    # Of the instances procd starts again when they end, those that run.
    running: frozenset[str]
    # The listening sockets, by their addresses' devices (placed).
    listening: frozenset[str]
    # Every user with its ids, every group with its id.
    accounts: frozenset[str]


def parse_sockets(listed: str, ephemeral: tuple[int, int]) -> tuple[Socket, ...]:
    """Return the listening sockets netstat ``listed``.

    That is every TCP listener and UDP socket on a port outside the
    ``ephemeral`` range.
    """
    low, high = ephemeral
    found: list[Socket] = []
    for line in listed.splitlines():
        columns = line.split()
        if not columns or not columns[0].startswith(("tcp", "udp")):
            continue
        address, _, port = columns[3].rpartition(":")
        owner = columns[-1].partition("/")[0]
        socket = Socket(
            columns[0], address, int(port), int(owner) if owner.isdigit() else None
        )
        if not low <= socket.port <= high:
            found.append(socket)
    return tuple(found)


def parse_devices(shown: str) -> dict[str, str]:
    """Return each address's device, from ``ip -o addr show``."""
    return {address: device for device, address in ADDRESS_LINE.findall(shown)}


def placed(socket: Socket, devices: Mapping[str, str]) -> str:
    """Return ``socket`` by its family and its address's device.

    The address itself may differ between two installs or two sessions
    (a unique local or link-local address the first boot made, the
    WAN's from the ISP); the device it is on does not. A socket on every
    address stands as ``*``, one on an address no device holds as that
    address.
    """
    family = "inet6" if ":" in socket.address else "inet"
    where = (
        "*"
        if socket.address in WILDCARDS
        else devices.get(socket.address, socket.address)
    )
    return f"{socket.protocol} {family} {where}:{socket.port}"


def sockets(router: Router) -> tuple[Socket, ...]:
    """Return the router's listening sockets on fixed ports."""
    low, high = map(int, router.run(f"cat {EPHEMERAL_PORTS}").split())
    return parse_sockets(router.run(LISTENING), (low, high))


def parse_parents(stats: str) -> dict[int, int]:
    """Return each process's parent, by pid, from their stat lines."""
    parents: dict[int, int] = {}
    for line in stats.splitlines():
        pid, _, rest = line.partition(" ")
        # The name ends at the line's last parenthesis; the state and
        # the parent follow it.
        after = rest.rpartition(")")[2].split()
        if pid.isdigit() and len(after) > 1:
            parents[int(pid)] = int(after[1])
    return parents


def descendants(parents: Mapping[int, int], pid: int) -> frozenset[int]:
    """Return ``pid`` and every process below it, by ``parents``."""
    found = {pid}
    grown = True
    while grown:
        below = {child for child, parent in parents.items() if parent in found}
        grown = not below <= found
        found |= below
    return frozenset(found)


def process_tree(router: Router, pid: int) -> frozenset[int]:
    """Return ``pid`` and every process below it on the router."""
    return descendants(parse_parents(router.run(PROCESSES)), pid)


def bus_objects(router: Router) -> frozenset[str]:
    """Return the objects on the router's ubus."""
    return frozenset(router.run("ubus list").split())


def parse_accounts(passwd: str, group: str) -> frozenset[str]:
    """Return every user with its ids, and every group with its id."""
    users = (line.split(":") for line in passwd.splitlines() if line)
    groups = (line.split(":") for line in group.splitlines() if line)
    return frozenset(
        [f"user {name} {uid}:{gid}" for name, _, uid, gid, *_ in users]
        + [f"group {name} {gid}" for name, _, gid, *_ in groups]
    )


def mask(options: str, generated: Collection[str]) -> frozenset[str]:
    """Return uci's ``options``, each line a value.

    The value of each option of ``generated`` stands masked: the first
    boot makes it anew.
    """
    masked: set[str] = set()
    for line in options.splitlines():
        name, equals, _ = line.partition("=")
        masked.add(
            f"{name}={GENERATED_VALUE}" if equals and name in generated else line
        )
    return frozenset(masked)


def read_state(router: Router, generated: Collection[str]) -> State:
    """Return what the router's configuration left of it.

    The uci options of ``generated`` count with their values masked.
    """
    held = router.services()
    devices = parse_devices(router.run(ADDRESSES))
    return State(
        options=mask(router.run("uci show"), generated),
        enabled=frozenset(router.run("ls /etc/rc.d").split()),
        instances=frozenset(
            f"{service}/{name}"
            for service, instances in held.items()
            for name in instances
        ),
        running=frozenset(
            f"{service}/{name}"
            for service, instances in held.items()
            for name, instance in instances.items()
            if instance.respawning and instance.pid is not None
        ),
        listening=frozenset(placed(socket, devices) for socket in sockets(router)),
        accounts=parse_accounts(
            router.run("cat /etc/passwd"), router.run("cat /etc/group")
        ),
    )


def settled_state(router: Router, generated: Collection[str]) -> State:
    """Return the router's state once two reads in a row agree.

    The reads are SETTLED_INTERVAL s apart (read_state).
    """
    last: list[State] = []

    def settled() -> State | None:
        state = read_state(router, generated)
        agreed = state if last and last[-1] == state else None
        last[:] = [state]
        return agreed

    return until(
        settled,
        timeout=SETTLE_TIMEOUT,
        every=SETTLED_INTERVAL,
        what="the router's state settled",
        notes=lambda: [f"the last read: {last[-1]}"] if last else [],
    )


def differences(state: State, other: State, names: tuple[str, str]) -> list[str]:
    """Return what tells ``state`` and ``other`` apart, one line each.

    ``names`` name the two in the lines.
    """
    lines: list[str] = []
    for part in fields(State):
        mine, theirs = getattr(state, part.name), getattr(other, part.name)
        lines += [
            f"{part.name}, {names[0]} alone: {line}" for line in sorted(mine - theirs)
        ]
        lines += [
            f"{part.name}, {names[1]} alone: {line}" for line in sorted(theirs - mine)
        ]
    return lines
