"""services/traffic-accounting: each LAN device's traffic, counted.

The module's router counts as the image configures it, with the
transparent proxy running, as it does on a router in use: a LAN
client's transfers of a set size against the emulated internet are read
back from the counts LuCI's page shows. What the proxy takes is counted
for its device under sing-box and for no one under honk, the limit the
capability states: a test of each backend alone (``proxy_backend``)
holds the counts to what the documentation says of them.
"""

import json
import re
import time
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.sandbox.topology import (
    DIRECT_TARGET,
    LAN_PREFIX,
    PROXIED_TARGET,
    PROXY,
)
from orbyt_tests.services import accounting
from orbyt_tests.services.accounting import Count, Transfer
from orbyt_tests.services.honk import HONK
from orbyt_tests.services.sing_box import SING_BOX

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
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
# A transfer after which a wait knows the counts current, and the
# largest share of a transfer's size that other traffic may come to.
MARK = 1024 * 1024
ELSE = 0.5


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
    assert more.sent < moved.received * ELSE, (moved, more)


@spec(CAPABILITY, "Each LAN device's forwarded traffic counted", "A download over IPv6")
def test_a_download_over_ipv6_is_counted(counted: Online) -> None:
    moved, more = _download(counted, 1)
    assert moved.holds(more.received), (moved, more)
    assert more.sent < moved.received * ELSE, (moved, more)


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
    assert more.received < moved.received * ELSE, (moved, more)


def _download_through_the_proxy(counted: Online) -> int:
    """Download over IPv4 through the proxy; return the bytes."""
    client = counted.client()
    assert client.probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
    # The LAN's own subnets are what is counted: the router's address
    # on the WAN, which the proxy's connections leave from, is no
    # device wherever the ISP puts it.
    _, command = accounting.wait_running(counted.router)
    over_ipv4 = {net for net in accounting.subnets(command) if ":" not in net}
    assert over_ipv4 == {LAN_PREFIX}
    size = accounting.download(client, PROXIED_TARGET[0], counted.addresses()[0])
    assert size == accounting.SIZE
    return size


def _most_elsewhere(router: Router, address: str, before: dict[str, Count]) -> int:
    """Return the most bytes any entry but ``address``'s gained."""
    gained = [
        now.since(before.get(other, Count()))
        for other, now in accounting.counts(router).items()
        if other != address
    ]
    return max((max(count.received, count.sent) for count in gained), default=0)


@pytest.mark.proxy_backend(SING_BOX.name)
@spec(
    CAPABILITY,
    "What the proxy takes counted for no other device",
    "A download through sing-box",
)
def test_a_download_through_sing_box_is_its_device_s(counted: Online) -> None:
    router, address = counted.router, counted.addresses()[0]
    before = accounting.counts(router)
    size = _download_through_the_proxy(counted)
    more = accounting.wait_counted(router, address, before, least=Count(received=size))
    assert Transfer(sent=size, received=size).holds(more.received), (size, more)
    # Once: the proxy's own connection for it is no device's.
    assert _most_elsewhere(router, address, before) < size * ELSE


@pytest.mark.proxy_backend(HONK.name)
@spec(
    CAPABILITY,
    "What the proxy takes counted for no other device",
    "A download through honk",
)
def test_a_download_through_honk_is_no_one_s(counted: Online) -> None:
    router, client = counted.router, counted.client()
    address = counted.addresses()[0]
    before = accounting.counts(router)
    size = _download_through_the_proxy(counted)
    ended = time.monotonic()
    # A direct transfer after it, and a refresh: the counts are then
    # current for everything the daemon sees.
    mark = accounting.transfer(
        client, DIRECT_TARGET[0], address, download=True, size=MARK
    ).received
    accounting.wait_counted(router, address, before, least=Count(received=mark))
    accounting.wait_refreshed(ended)
    # The device has the direct transfer's bytes and not the proxied
    # one's: the limit the capability states. A count here that holds
    # both says the limit is gone, and the specification with it.
    own = accounting.counts(router)[address].since(before.get(address, Count()))
    assert mark <= own.received < size * ELSE, (size, own)
    # And no other entry took them: not the router's, not a device's.
    assert _most_elsewhere(router, address, before) < size * ELSE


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
