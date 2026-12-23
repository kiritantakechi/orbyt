"""services/traffic-accounting: what the proxy takes.

A proxied transfer is counted for its device under sing-box and for no
one under honk, the limit the capability states.
"""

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
from orbyt_tests.services.accounting import ELSE, Count, Transfer
from orbyt_tests.services.honk import HONK
from orbyt_tests.services.proxy import EACH_BACKEND
from orbyt_tests.services.sing_box import SING_BOX

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "services/traffic-accounting"
# A transfer after which a wait knows the counts current.
MARK = 1024 * 1024


@pytest.fixture(scope="module")
def counted(proxy: Online) -> Online:
    """Await the accounting as the image starts it, the proxy on."""
    accounting.wait_running(proxy.router)
    return proxy


def _download(counted: Online) -> int:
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


@SING_BOX.alone
@spec(
    CAPABILITY,
    "What the proxy takes counted for no other device",
    "A download through sing-box",
)
def test_a_download_through_sing_box_is_its_device_s(counted: Online) -> None:
    router, address = counted.router, counted.addresses()[0]
    before = accounting.counts(router)
    size = _download(counted)
    more = accounting.wait_counted(router, address, before, least=Count(received=size))
    assert Transfer(sent=size, received=size).holds(more.received), (size, more)
    # Once: the proxy's own connection for it is no device's.
    assert _most_elsewhere(router, address, before) < size * ELSE


@HONK.alone
@spec(
    CAPABILITY,
    "What the proxy takes counted for no other device",
    "A download through honk",
)
def test_a_download_through_honk_is_no_one_s(counted: Online) -> None:
    router, client = counted.router, counted.client()
    address = counted.addresses()[0]
    before = accounting.counts(router)
    size = _download(counted)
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
