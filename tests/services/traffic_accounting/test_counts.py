"""services/traffic-accounting: each LAN device's traffic, counted.

The module's router counts as the image configures it, with the
transparent proxy running, as it does on a router in use: a LAN
client's transfers of a set size against the emulated internet are read
back from the counts LuCI's page shows. Whose the transfers are that the
proxy takes, test_proxy.py has.
"""

import json
import re
import time
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.sandbox.topology import DIRECT_TARGET
from orbyt_tests.services import accounting
from orbyt_tests.services.accounting import Count, Transfer

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online

CAPABILITY = "services/traffic-accounting"
MENU = "/usr/share/luci/menu.d/luci-app-nlbwmon.json"
VIEWS = "/www/luci-static/resources/view/nlbw"
# LuCI's Simplified Chinese catalogue of the pages.
CATALOGUE = "/usr/lib/lua/luci/i18n/nlbwmon.zh-cn.lmo"
# The data LuCI's page asks for, by device.
PAGE_DATA = (
    f"{accounting.ACTION} download -g family,mac,ip,layer7 -o -rx_bytes,-tx_bytes"
)
# A period's file among the files an upgrade keeps.
KEPT_DATABASE = re.compile(
    rf"^{accounting.DIRECTORY}/\d{{8}}\.db(\.gz)?$", re.MULTILINE
)
# How many connections go over each of IPv4 and IPv6. The kernel hands
# the daemon this many in a dozen messages, and as the entries of the
# two families differ in size, a message's end falls anywhere in one.
CONNECTIONS = 400


@pytest.fixture(scope="module")
def counted(proxy: Online) -> Online:
    """Await the accounting as the image starts it, the proxy on."""
    accounting.wait_running(proxy.router)
    return proxy


def _download(counted: Online, family: int) -> tuple[Transfer, Count]:
    """Download over one family; return it and what it counted."""
    router = counted.router
    address = counted.addresses()[family]
    before = accounting.counts(router)
    moved = accounting.transfer(
        counted.client(), DIRECT_TARGET[family], address, download=True
    )
    least = Count(received=moved.received)
    return moved, accounting.wait_counted(router, address, before, least=least)


@spec(CAPABILITY, "Each LAN device's forwarded traffic counted", "A download over IPv4")
def test_a_download_over_ipv4_is_counted(counted: Online) -> None:
    moved, more = _download(counted, 0)
    assert moved.holds(more.received), (moved, more)
    # The other direction carried its acknowledgements alone.
    assert more.sent < moved.received * accounting.ELSE, (moved, more)


@spec(CAPABILITY, "Each LAN device's forwarded traffic counted", "A download over IPv6")
def test_a_download_over_ipv6_is_counted(counted: Online) -> None:
    moved, more = _download(counted, 1)
    assert moved.holds(more.received), (moved, more)
    assert more.sent < moved.received * accounting.ELSE, (moved, more)


@spec(CAPABILITY, "Each LAN device's forwarded traffic counted", "An upload")
def test_an_upload_is_counted(counted: Online) -> None:
    router = counted.router
    address = counted.addresses()[0]
    before = accounting.counts(router)
    moved = accounting.transfer(
        counted.client(), DIRECT_TARGET[0], address, download=False
    )
    least = Count(sent=moved.received)
    more = accounting.wait_counted(router, address, before, least=least)
    assert moved.holds(more.sent), (moved, more)
    assert more.received < moved.received * accounting.ELSE, (moved, more)


@spec(
    CAPABILITY,
    "Each LAN device's forwarded traffic counted",
    "Many connections at once",
)
def test_each_of_many_connections_is_counted(counted: Online) -> None:
    router = counted.router
    addresses = counted.addresses()
    before = accounting.counts(router)
    sent = [
        accounting.connect(counted.client(), target, address, connections=CONNECTIONS)
        for target, address in zip(DIRECT_TARGET, addresses, strict=True)
    ]
    # Every connection's datagram: one missing is one not counted.
    for address, least in zip(addresses, sent, strict=True):
        accounting.wait_counted(router, address, before, least=Count(sent=least))


@spec(CAPABILITY, "Accounting resumes after its daemon ends", "The daemon killed")
def test_a_killed_daemon_is_back_and_counts(counted: Online) -> None:
    router = counted.router
    address = counted.addresses()[0]
    start = accounting.counts(router).get(address, Count())
    kept, _ = _download(counted, 0)
    # The daemon writes its counts down when it refreshes them.
    accounting.wait_refreshed(time.monotonic())
    old, _ = accounting.wait_running(router)
    router.run(f"kill -9 {old}")
    accounting.wait_running(router, old=old)
    back = accounting.counts(router).get(address, Count())
    assert back.since(start).received >= kept.received, (start, back)
    moved, more = _download(counted, 0)
    assert moved.holds(more.received), (moved, more)


@spec(CAPABILITY, "The counts in the web interface", "The pages and their data")
def test_the_pages_are_in_the_web_interface(counted: Online) -> None:
    router = counted.router
    menu = json.loads(router.run(f"cat {MENU}"))
    pages = {f"admin/services/nlbw/{page}" for page in ("display", "config", "backup")}
    assert pages <= set(menu)
    for view in ("display", "config", "backup"):
        assert router.returncode(f"[ -s {VIEWS}/{view}.js ]") == 0, view
    assert router.returncode(f"[ -s {CATALOGUE} ]") == 0
    # The page's data holds the device, by its address, after a
    # transfer of its own.
    address = counted.addresses()[0]
    moved, _ = _download(counted, 0)
    shown = json.loads(router.run(PAGE_DATA))
    ip, received = (shown["columns"].index(name) for name in ("ip", "rx_bytes"))
    listed = sum(row[received] for row in shown["data"] if row[ip] == address)
    assert listed >= moved.received


@spec(CAPABILITY, "Counts kept through restarts and upgrades", "On the upgrade's list")
def test_the_counts_are_on_the_upgrade_s_list(counted: Online) -> None:
    router = counted.router
    _download(counted, 0)
    router.run(accounting.COMMIT)
    kept = router.run("sysupgrade -l")
    assert KEPT_DATABASE.search(kept), kept
    # Written once an hour, and where an upgrade finds it.
    _, command = accounting.wait_running(router)
    assert command[command.index("-o") + 1] == accounting.DIRECTORY
    assert command[command.index("-i") + 1] == "1h"


@spec(
    CAPABILITY,
    "Counts kept through restarts and upgrades",
    "After a restart of the router",
)
def test_the_counts_outlast_a_restart_of_the_router(counted: Online) -> None:
    router = counted.router
    address = counted.addresses()[0]
    _download(counted, 0)
    before = accounting.counts(router)[address]
    counted.reboot()
    accounting.wait_running(router)
    after = accounting.counts(router)[address]
    assert after.received >= before.received, (before, after)
    assert after.sent >= before.sent, (before, after)
