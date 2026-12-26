"""The fixtures of the online router (module-boundaries D6).

They cover what runs on it too.

A module dials in at the emulated ISP once; the transparent proxy (the
backend under test, proxy.BACKEND), the emulated internet's names and
CA, and the test app's Pod build on that session.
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


# What reads the datapath's state, kept with the module that dials in.
DATAPATH = pytest.StashKey[Callable[[], str]]()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip each test of the proxy that is not for ``BACKEND``.

    Such a test carries ``proxy_backend`` with the names of the backends
    it is for.
    """
    for item in items:
        marker = item.get_closest_marker("proxy_backend")
        if marker is not None and BACKEND.name not in marker.args:
            reason = f"for {marker.args[0]}; the proxy's backend is {BACKEND.name}"
            item.add_marker(pytest.mark.skip(reason=reason))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Add the datapath's state to the report of a failed test.

    The test's module had dialled in at the ISP, or was dialling in
    (failure-diagnostics D3). A fixture that fails setting the router up
    or putting it back is such a failure as well.
    """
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
    """Dial in at the ISP for the module."""
    request.node.stash[DATAPATH] = partial(datapath_state, module_router, isp, network)
    return Online.dial(module_router, isp, network)


@pytest.fixture(scope="module")
def internet_zone(online: Online) -> Online:
    """Let the emulated internet through dnsmasq's rebind protection.

    (Online.let_internet_through)
    """
    online.let_internet_through()
    return online


@pytest.fixture(scope="module")
def proxy(online: Online) -> Iterator[Online]:
    """Run the transparent proxy for the module.

    The backend under test runs with the test configuration.
    """
    proxy_start(online.router)
    yield online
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
