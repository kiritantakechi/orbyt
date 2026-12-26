"""What a failed test's report shows of the router online.

``datapath_state`` reads it all (failure-diagnostics D3): each LAN
client's addresses and routes, the router's WAN and its log with the
firewall's reloads, dnsmasq, which serves the clients' leases, the
kernel's storage messages (a full or failing overlay shows there) and
the processes it killed for memory, the backend's log (Backend.log) and
the ISP's sessions with its log.
"""

from functools import partial
from typing import TYPE_CHECKING

from orbyt_tests.device.shell import REACHABLE_TIMEOUT
from orbyt_tests.services.online import LAN_CLIENTS
from orbyt_tests.services.proxy import BACKEND

if TYPE_CHECKING:
    from collections.abc import Callable

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.isp import ISP
    from orbyt_tests.sandbox.net import Network

CLIENT_STATE = (
    ("ip", "addr", "show", "dev", "eth0"),
    ("ip", "-4", "route"),
    ("ip", "-6", "route"),
)
# dnsmasq ends, waits, is stopped or has no range to give, and each
# leaves the LAN without leases: its log since the boot, with ujail's
# and procd's own lines beside it, what procd holds of it, the ranges
# written for it with what the probes for other DHCP servers found, the
# sockets it listens on with what waits there unread, and where each
# process of it waits in the kernel. The brackets keep the command from
# finding itself.
DNSMASQ_RANGES = (
    "{ grep -H dhcp-range /var/etc/dnsmasq.conf.*;"
    " grep -H . /var/run/dnsmasq.dhcp-probe/*; } 2>&1"
)
DNSMASQ_WAITS = (
    "for pid in $(pgrep -f '[d]nsmasq'); do"
    " tr '\\0' ' ' </proc/$pid/cmdline; echo;"
    " grep -E '^(Pid|PPid|State|Sig)' /proc/$pid/status;"
    " cat /proc/$pid/syscall /proc/$pid/stack; ls -l /proc/$pid/fd;"
    " done 2>&1"
)
ROUTER_STATE = (
    "ifstatus wan",
    "ifstatus wan6",
    "logread | grep -e pppd -e odhcp6c -e odhcpd -e netifd -e firewall | tail -n 60",
    "logread | grep -e dnsmasq -e ujail -e procd: | tail -n 200",
    'ubus call service list \'{"name": "dnsmasq"}\'',
    DNSMASQ_RANGES,
    DNSMASQ_WAITS,
    "netstat -lnup",
    "dmesg | grep -iE 'f2fs|mmc|I/O error|no space|killed process' | tail -n 20",
    BACKEND.log,
)
ISP_LOG_LINES = 40


def _part(title: str, read: Callable[[], str | None]) -> str:
    """Return ``title`` and what ``read`` returns.

    If it returned nothing, say why.
    """
    try:
        shown = read()
    # A report of a failure must not fail itself: any error is shown
    # instead.
    except Exception as error:  # noqa: BLE001
        shown = f"({type(error).__name__}: {error})"
    return f"--- {title}\n{'(no answer)' if shown is None else shown}"


def datapath_state(router: Router, isp: ISP, network: Network) -> str:
    """Return the state of the router online and its networks as text.

    Each part is read on its own, and one that cannot be read says why.
    The router is asked first whether it answers at all, so that a
    router that does not costs seconds, not a connection's wait for each
    of its parts (test-fidelity D10).
    """
    parts = [
        _part(f"{name}$ {' '.join(command)}", partial(network[name].run, *command))
        for name in LAN_CLIENTS
        for command in CLIENT_STATE
    ]
    if router.is_reachable():
        parts += [
            _part(f"router$ {command}", partial(router.try_run, command))
            for command in ROUTER_STATE
        ]
    else:
        parts.append(f"--- router\n(no new connection within {REACHABLE_TIMEOUT} s)")
    parts += [
        _part("ISP sessions", lambda: "\n".join(map(str, isp.sessions()))),
        _part("ISP pppd log", partial(isp.log, ISP_LOG_LINES)),
    ]
    return "\n".join(parts)
