"""Descriptor for a transparent proxy backend running on the router.

``services.honk`` and ``services.sing_box`` each define a ``Backend``
instance; ``services.proxy`` selects and drives the active backend.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.device.paths import health_check

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from orbyt_tests.device.router import Router

# Control-plane lifeline processes that always bypass the proxy and
# egress directly regardless of proxy routing rules.
LIFELINES = (
    "udhcpc",
    "odhcp6c",
    "ntpd",
    "dnsmasq",
    "tailscaled",
    "derper",
    "cloudflared",
)
# Shell predicate verifying that NFQUEUE $queue is bound to a netfilter
# netlink socket (protocol 12) owned by process $pid.
QUEUE_OWNED = (
    "port=$(awk -v queue=$queue '$1 == queue { print $2 }'"
    " /proc/net/netfilter/nfnetlink_queue)"
    ' && inode=$(awk -v port="$port"'
    " '$2 == 12 && $3 == port { print $10 }' /proc/net/netlink)"
    ' && [ -n "$inode" ] && ls -l /proc/$pid/fd | grep -q "socket:\\[$inode\\]"'
)


@dataclass(frozen=True, slots=True)
class Backend:
    """Runtime and datapath descriptor for a proxy backend."""

    # Service name used by /etc/rc.d, healthchecks, and UCI selection.
    name: str
    # Executable path passed to pidof so ujail wrapper processes sharing
    # the service name are not matched.
    program: str
    # Version command and expected upstream release string.
    version: str
    release: str
    # Rendered backend configuration path written by orbyt-proxy.
    rendered: str
    # Open state file path keyed by storage tier ("data disk" or "RAM").
    state: Mapping[str, str]
    # Shell command succeeding while residual datapath hooks remain, and
    # diagnostic command dumping datapath state on timeout.
    left: str
    shown: str
    # Expected tc BPF programs on LAN bridges (br-lan, podman0), L3 LAN
    # tunnels (tailscale0, wg0), and WAN. Empty for sing-box.
    lan_bridge: Mapping[str, list[str]]
    lan_tunnel: Mapping[str, list[str]]
    wan: Mapping[str, list[str]]
    # Backend-owned nftables tables.
    tables: tuple[str, ...]
    # Lifelines matched by process name or UID (sing-box exempts DHCP
    # clients by UDP port instead).
    lifelines: tuple[str, ...]
    # Readiness check confirming that PID has installed its datapath.
    ready: Callable[[Router, str], bool]
    # Web dashboard path served on the backend API port.
    web_ui: str

    @property
    def alone(self) -> pytest.MarkDecorator:
        """Return a pytest marker restricting a test to this backend."""
        return pytest.mark.proxy_backend(self.name)

    @property
    def service(self) -> str:
        """Return the backend's init script path."""
        return f"/etc/init.d/{self.name}"

    @property
    def healthcheck(self) -> str:
        """Return the backend's ``orbyt-healthcheck`` script path."""
        return health_check(f"50-{self.name}")

    @property
    def log(self) -> str:
        """Return a command printing recent non-debug syslog lines."""
        return f"logread -e {self.name} | grep -v -E ' DEBUG( |\\[)' | tail -n 40"
