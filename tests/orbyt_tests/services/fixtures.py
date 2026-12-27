"""Pytest fixtures for an online router and its network services.

Dials the emulated PPPoE ISP once per module and layers transparent
proxy setup (``proxy.BACKEND``), DNS rebind exemptions, sandbox CA
trust, and the test application Pod on top of that session.
"""

from collections.abc import (
    Callable,
    Generator,
)
from functools import partial
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.device.trust import trust_ca
from orbyt_tests.services import app
from orbyt_tests.services.online import Online
from orbyt_tests.services.proxy import BACKEND, proxy_start, proxy_stop
from orbyt_tests.services.report import datapath_state

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk
    from orbyt_tests.sandbox.isp import ISP
    from orbyt_tests.sandbox.net import Network


# Stash key storing the datapath state reader for dialed modules.
DATAPATH = pytest.StashKey[Callable[[], str]]()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip ``proxy_backend`` tests not targeting ``BACKEND``."""
    for item in items:
        marker = item.get_closest_marker("proxy_backend")
        if marker is not None and BACKEND.name not in marker.args:
            reason = f"for {marker.args[0]}; the proxy's backend is {BACKEND.name}"
            item.add_marker(pytest.mark.skip(reason=reason))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Attach a ``datapath`` report section on online test failure."""
    del call
    report = yield
    if report.failed:
        for node in item.listchain():
            if (state := node.stash.get(DATAPATH, None)) is not None:
                report.sections.append(("datapath", state()))
    return report


@pytest.fixture(scope="module")
def online(
    request: pytest.FixtureRequest, module_router: Router, isp: ISP, network: Network
) -> Online:
    """Dial the emulated ISP and return the online router handle."""
    request.node.stash[DATAPATH] = partial(datapath_state, module_router, isp, network)
    return Online.dial(module_router, isp, network)


@pytest.fixture(scope="module")
def internet_zone(online: Online) -> Online:
    """Allow sandbox domains past ``dnsmasq`` rebind protection."""
    online.let_internet_through()
    return online


@pytest.fixture(scope="module")
def proxy(online: Online) -> Iterator[Online]:
    """Start the transparent proxy backend under test for the module."""
    proxy_start(online.router)
    try:
        yield online
    finally:
        proxy_stop(online.router)


@pytest.fixture(scope="module")
def trusted_ca(internet_zone: Online) -> Online:
    """Have the router resolve and trust the emulated internet.

    That covers its servers, trusted through the test CA.
    """
    trust_ca(internet_zone.router, internet_zone.network.layout.pki)
    return internet_zone


@pytest.fixture(scope="module")
def app_pod(trusted_ca: Online, data_disk: Disk, app_image: str) -> Online:
    """Declare the app Pod on the data disk and wait for it to run.

    Wait until orbyt-containers has started it.
    """
    del data_disk  # requested for the Pod's place
    app.declare(trusted_ca.router, app_image)
    app.wait_running(trusted_ca.router)
    return trusted_ca
