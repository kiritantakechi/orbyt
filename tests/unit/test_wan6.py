"""The waits for the router to settle online (services.datapath).

wan6 settles with the delegated prefix and an address of the prefix the
ISP advertises, and is steady once it has stayed up WAN6_STEADY s since:
odhcp6c can start its DHCPv6 exchange over after wan6 settled. The
interface events' hotplug handlers, the firewall's reloads among them,
are done once no process runs them.
"""

import pytest

from orbyt_tests.sandbox.isp import DELEGATED_PREFIX
from orbyt_tests.services.datapath import (
    WAN6_STEADY,
    is_iface_hotplug_running,
    is_wan6_settled,
    is_wan6_steady,
)

DELEGATED = frozendict({"address": str(DELEGATED_PREFIX.network_address), "mask": 56})
# odhcp6c's address in the ISP's WAN prefix, and one outside it.
ADVERTISED = frozendict({"address": "2001:db8:0:1:88c9:3c10:40c3:957c", "mask": 64})
ELSEWHERE = frozendict({"address": "2001:db8:5::1", "mask": 64})

# Command lines as the router lists them (device.arguments): netifd's
# handlers of an interface event, a handler of another subsystem, and
# the shell that lists them.
IFACE_HANDLERS = "/bin/sh /sbin/hotplug-call iface "
DHCP_HANDLERS = "/bin/sh /sbin/hotplug-call dhcp "
LISTING = "sh -c for cmdline in /proc/[0-9]*/cmdline; do tr '\\0' ' ' <$cmdline; done "


@pytest.mark.parametrize("addresses", [[ADVERTISED], [ELSEWHERE, ADVERTISED]])
def test_wan6_settles_with_the_delegation_and_an_advertised_address(
    addresses: list[dict[str, object]],
) -> None:
    assert is_wan6_settled({"ipv6-prefix": [DELEGATED], "ipv6-address": addresses})


@pytest.mark.parametrize(
    "status",
    [
        # Bound before the advertisement came.
        {"ipv6-prefix": [DELEGATED], "ipv6-address": []},
        {"ipv6-prefix": [DELEGATED], "ipv6-address": [ELSEWHERE]},
        # The advertisement taken, the delegation not yet.
        {"ipv6-prefix": [], "ipv6-address": [ADVERTISED]},
    ],
    ids=["no-address", "address-elsewhere", "no-delegation"],
)
def test_wan6_has_not_settled_without_both(status: dict[str, object]) -> None:
    assert not is_wan6_settled(status)


def test_wan6_is_steady_once_up_long_enough_settled() -> None:
    settled = {"ipv6-prefix": [DELEGATED], "ipv6-address": [ADVERTISED]}
    assert is_wan6_steady({**settled, "uptime": WAN6_STEADY})
    # Settled, but just up again: it went down and up once more, as in
    # run 47518900393 (uptime 1).
    assert not is_wan6_steady({**settled, "uptime": 1})
    assert not is_wan6_steady({**settled, "uptime": WAN6_STEADY - 1})
    # Down: netifd reports no uptime.
    assert not is_wan6_steady(settled)
    # Up long enough, not settled.
    assert not is_wan6_steady({"ipv6-prefix": [], "ipv6-address": [], "uptime": 600})


@pytest.mark.parametrize(
    ("lines", "running"),
    [
        (f"/sbin/procd \n{IFACE_HANDLERS}\nfw4 -q reload \n{LISTING}", True),
        (f"/sbin/procd \n{DHCP_HANDLERS}\n{LISTING}", False),
        (f"/sbin/procd \n/sbin/netifd \n{LISTING}", False),
    ],
    ids=["iface", "other-subsystem", "none"],
)
def test_iface_hotplug_handlers_are_told_by_their_command_line(
    lines: str, *, running: bool
) -> None:
    assert is_iface_hotplug_running(lines) is running
