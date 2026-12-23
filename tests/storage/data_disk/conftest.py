"""Fixtures of the data disk's tests (r4s-services D1, D10).

A module's data disk is a blank image made the data disk with
``orbyt-data init`` (the ``data_disk`` fixture); the app Pod is declared
on it, so that the container service has something to start. A spare
disk comes and goes for the tests that need a second one. Each test asks
for the state it needs, the disk in (``pod``) or a boot without it
(``without_disk``), and the fixture brings the router there from
whatever state the test before left: the tests without the disk share
one boot while it stays out, and a test with the disk after them has it
plugged back in, as a disk that comes late is.
"""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests.device.storage import Disk, removed
from orbyt_tests.services import dependents

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.device.emu import Emulator
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online


@pytest.fixture
def pod(app_pod: Online, data_disk: Disk) -> Online:
    """Return the module's router, the app Pod running from its disk."""
    if data_disk.port is None:
        dependents.plug_in(app_pod.router, data_disk)
    else:
        dependents.wait_pod(app_pod.router)
    return app_pod


@pytest.fixture
def without_disk(app_pod: Online, data_disk: Disk) -> Online:
    """Return the module's router booted without the data disk.

    The disk is pulled out while the router is off, as it is best
    moved. The tests that need it share the boot while it stays out.
    """
    if data_disk.port is not None:
        app_pod.reboot(while_off=data_disk.unplug)
    return app_pod


@pytest.fixture
def spare(emulator: Emulator, module_router: Router, tmp_path: Path) -> Iterator[Disk]:
    """Provide a second blank disk, pulled out after the test.

    The router has let it go before the next test plugs its own in,
    which could otherwise take the old block device for the new one
    (test-fidelity D8).
    """
    disk = Disk.blank(emulator, tmp_path, "spare")
    yield disk
    if disk.port is not None:
        disk.unplug()
        removed(module_router, disk)
