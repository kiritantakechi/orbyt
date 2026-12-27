"""Failure diagnostics for an online router and its sandbox peers.

``datapath_state`` captures LAN client addresses and routes, router WAN
status and daemon logs, ``dnsmasq`` DHCP leases and kernel wait states,
kernel storage/OOM messages, active proxy backend logs, and ISP PPPoE
session state.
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
# Inspect dnsmasq configuration, DHCP server probe results, process
# status, kernel wait channel, and open descriptors when LAN DHCP fails.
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
    """Format diagnostic section ``title`` from ``read()`` safely."""
    try:
        shown = read()
    except Exception as error:  # noqa: BLE001 # diagnostics must never mask test failure
        shown = f"({type(error).__name__}: {error})"
    return f"--- {title}\n{'(no answer)' if shown is None else shown}"


def datapath_state(router: Router, isp: ISP, network: Network) -> str:
    """Collect a diagnostic report for ``router``, ``isp``, and LAN.

    Checks ``router.is_reachable()`` once up front so an unreachable
    guest fails fast rather than incurring a full SSH timeout per query.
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
