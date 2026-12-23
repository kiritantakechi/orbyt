"""storage/data-disk: the proxy's state, on the disk while there is one.

The state is its backend's (Backend.state), so the tests run against
each of them (sing-box-backend D9).
"""

from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.storage import (
    MOUNT,
    PLUG_TIMEOUT,
    Disk,
    announce,
    boot_disk_entries,
    mount_options,
    wait_mounted,
)
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import PROXIED_TARGET, PROXY
from orbyt_tests.services.proxy import (
    BACKEND,
    EACH_BACKEND,
    PROXY_TIMEOUT,
    proxy_on,
    proxy_pid,
    proxy_start,
    proxy_stop,
    proxy_triggered,
)

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "storage/data-disk"


@spec(
    CAPABILITY,
    "The proxy's state follows the data disk",
    "Data disk mounted and unmounted",
)
def test_the_proxy_s_state_follows_the_data_disk(
    pod: Online, data_disk: Disk, proxy: Online
) -> None:
    del proxy  # the proxy on, its state where the disk is
    router = pod.router
    proxy_on(router, "data disk")
    announce(router, data_disk, "remove")
    try:
        until(
            lambda: mount_options(router) is None,
            timeout=PLUG_TIMEOUT,
            what=f"{MOUNT} unmounted",
        )
        proxy_on(router, "RAM")
        assert boot_disk_entries(router) == []
    finally:
        announce(router, data_disk, "add")
        wait_mounted(router)
    proxy_on(router, "data disk")
    assert pod.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(
    CAPABILITY,
    "The proxy's state follows the data disk",
    "Proxy stopped as the data disk goes",
)
def test_a_proxy_stopped_as_the_disk_goes_stays_stopped(
    pod: Online, data_disk: Disk, proxy: Online
) -> None:
    del proxy  # the proxy on, its state where the disk is
    router = pod.router
    proxy_on(router, "data disk")
    # The backend held still, as one slow to shut down is: procd's stop
    # of it waits for its term timeout, through procd's run of the
    # unmount's command.
    router.run(f"kill -STOP {proxy_pid(router)}")
    announce(router, data_disk, "remove")
    try:
        # The backend's restart off the disk queued, and the backend
        # stopped before procd has run it.
        until(
            lambda: proxy_triggered(router),
            timeout=PLUG_TIMEOUT,
            every=0.2,
            what=f"{BACKEND.name}'s trigger command for the unmount",
        )
        proxy_stop(router)
        until(
            lambda: not proxy_triggered(router),
            timeout=PROXY_TIMEOUT,
            what=f"{BACKEND.name}'s trigger commands run",
        )
        assert not proxy_pid(router)
    finally:
        announce(router, data_disk, "add")
        wait_mounted(router)
        proxy_start(router)


@spec(
    CAPABILITY, "The proxy's state follows the data disk", "Boot without the data disk"
)
def test_the_proxy_keeps_its_state_in_ram_without_the_data_disk(
    proxy: Online, without_disk: Online
) -> None:
    del proxy  # enabled before, it starts with the boot
    router = without_disk.router
    proxy_on(router, "RAM")
    assert without_disk.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
    assert boot_disk_entries(router) == []
