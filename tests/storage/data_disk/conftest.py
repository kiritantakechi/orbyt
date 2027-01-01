"""Fixtures for USB data disk tests.

Each module initializes a blank image as the data disk via
``orbyt-data init`` (the ``data_disk`` fixture) with the app Pod
declared on it so container startup is exercised. A spare blank disk is
attached and detached per test when a second block device is needed.
Tests request either an attached state (``pod``) or a diskless boot
(``without_disk``), transitioning cleanly from the prior test's state so
diskless tests share a single boot and subsequent attached tests
exercise late hotplug.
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
    """Provide a second blank disk, unplugged after the test.

    Wait for the kernel to release the block device before the next test
    attaches another disk on the same port.
    """
    disk = Disk.blank(emulator, tmp_path, "spare")
    yield disk
    if disk.port is not None:
        disk.unplug()
        removed(module_router, disk)


@pytest.fixture
def for_spare(without_disk: Online, spare: Disk) -> Iterator[Online]:
    """Return the router without its disk, to take ``spare`` as one.

    After the test the module's data disk is named again, and the
    router booted without either, as the tests without the disk share
    it.
    """
    router = without_disk.router
    named = router.run("uci get fstab.orbytdata.uuid")
    yield without_disk
    router.uci(f"set fstab.orbytdata.uuid={named}", "fstab")
    without_disk.reboot(while_off=spare.unplug)
