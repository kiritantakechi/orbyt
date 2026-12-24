"""A backend of the proxy, as the tests find it on the router.

``services.honk`` and ``services.sing_box`` describe one each;
``services.proxy`` runs the one under test.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.device.paths import health_check

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from orbyt_tests.device.router import Router

# The router's lifelines, which the proxy sends direct whatever the
# configuration says (honk-router-traffic D2), by the names of their
# processes.
LIFELINES = ("udhcpc", "odhcp6c", "ntpd", "dnsmasq", "tailscaled", "cloudflared")
# Whether the queue $queue is bound by a socket of process $pid: its
# peer port names a netfilter netlink socket (/proc/net/netlink:
# protocol 12), whose inode the process holds among its descriptors.
QUEUE_OWNED = (
    "port=$(awk -v queue=$queue '$1 == queue { print $2 }'"
    " /proc/net/netfilter/nfnetlink_queue)"
    ' && inode=$(awk -v port="$port"'
    " '$2 == 12 && $3 == port { print $10 }' /proc/net/netlink)"
    ' && [ -n "$inode" ] && ls -l /proc/$pid/fd | grep -q "socket:\\[$inode\\]"'
)


@dataclass(frozen=True, slots=True)
class Backend:
    """A backend of the proxy, as the tests find it on the router.

    The tests run against one, ``BACKEND`` (sing-box-backend D9).
    """

    # Its service's name, which its rc.d links, its health check and the
    # proxy's selection (PROXY_SELECTION) take.
    name: str
    # The file its process runs, by which busybox's pidof finds that
    # process alone: by its name pidof would also find the jail procd
    # runs it in, which takes the service's name (sing-box's).
    program: str
    # The command that prints its version, and the release it prints.
    version: str
    release: str
    # Its configuration, where the engine renders it.
    rendered: str
    # The file it holds open in its data directory, on the data disk and
    # in RAM (/var/lib, which the kernel names by /var's target, /tmp).
    state: Mapping[str, str]
    # A command that succeeds while any of its datapath is left, and one
    # that shows its datapath, for a failed wait's notes.
    left: str
    shown: str
    # Its programs on the tc hooks: of a bridge of the LAN side (br-lan,
    # podman0), of a device of it without Ethernet headers (tailscale0,
    # wg0), and of the WAN. sing-box puts none anywhere.
    lan_bridge: Mapping[str, list[str]]
    lan_tunnel: Mapping[str, list[str]]
    wan: Mapping[str, list[str]]
    # Its own nftables tables.
    tables: tuple[str, ...]
    # The lifelines it tells by their processes or their users: sing-box
    # tells the DHCP clients by their ports alone (sing-box-backend D3).
    lifelines: tuple[str, ...]
    # Whether the process of a pid has set up its datapath.
    ready: Callable[[Router, str], bool]
    # Its web UI's path under its API's address.
    web_ui: str

    @property
    def alone(self) -> pytest.MarkDecorator:
        """Return the mark of a test of this backend's own.

        It runs against no other (sing-box-backend D9).
        """
        return pytest.mark.proxy_backend(self.name)

    @property
    def service(self) -> str:
        """Return its init script."""
        return f"/etc/init.d/{self.name}"

    @property
    def healthcheck(self) -> str:
        """Return its check for orbyt-healthcheck."""
        return health_check(f"50-{self.name}")

    @property
    def log(self) -> str:
        """Return the command that shows the end of its log.

        Its debug lines are left out: the test configuration turns them
        on, and they bury the rest (honk writes " DEBUG ", sing-box
        "DEBUG[<seconds>]").
        """
        return f"logread -e {self.name} | grep -v -E ' DEBUG( |\\[)' | tail -n 40"
