"""storage/data-disk: proxy state directory across data disk mounts.

Each backend stores its persistent state on the data disk while mounted
and falls back to RAM otherwise, so these scenarios run against every
backend.
"""

from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.storage import (
    MOUNT,
    PLUG_TIMEOUT,
    Disk,
    announce,
    boot_disk_entries,
    interrupt,
    mount_options,
    wait_mounted,
    write_protected,
)
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import PROXIED_TARGET, PROXY
from orbyt_tests.services.proxy import (
    BACKEND,
    EACH_BACKEND,
    PROXY_TIMEOUT,
    proxy_on,
    proxy_pid,
    proxy_restart,
    proxy_start,
    proxy_stop_slowly,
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
    # Hold the backend with SIGSTOP so the unmount-triggered restart off
    # the disk does not complete before the explicit stop arrives.
    stopped = proxy_pid(router)
    router.run(f"kill -STOP {stopped}")
    try:
        announce(router, data_disk, "remove")
        until(
            lambda: proxy_triggered(router),
            timeout=PLUG_TIMEOUT,
            every=0.2,
            what=f"{BACKEND.name}'s trigger command for the unmount",
        )
        proxy_stop_slowly(router)
        until(
            lambda: not proxy_triggered(router),
            timeout=PROXY_TIMEOUT,
            what=f"{BACKEND.name}'s trigger commands run",
        )
        assert not proxy_pid(router)
    finally:
        router.run(f"kill -CONT {stopped} 2>/dev/null || true")
        announce(router, data_disk, "add")
        wait_mounted(router)
        proxy_start(router)


@spec(
    CAPABILITY,
    "A starting proxy follows the data disk",
    "Data disk gone for a moment as the proxy starts",
)
def test_a_proxy_that_starts_as_the_disk_goes_follows_it(
    pod: Online, data_disk: Disk, proxy: Online
) -> None:
    del proxy  # the proxy on, its state where the disk is
    router = pod.router
    proxy_on(router, "data disk")
    router.run(f"{BACKEND.service} stop", timeout=PROXY_TIMEOUT)
    router.detach(f"{BACKEND.service} start")
    interrupt(router, data_disk)
    wait_mounted(router)
    proxy_on(router, "data disk")
    assert pod.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(
    CAPABILITY,
    "The proxy's state follows the data disk",
    "Data disk that takes no writes",
)
def test_the_proxy_runs_while_the_data_disk_takes_no_writes(
    pod: Online, data_disk: Disk, proxy: Online
) -> None:
    del data_disk, proxy  # the proxy on, its state where the disk is
    router = pod.router
    proxy_on(router, "data disk")
    try:
        with write_protected(router):
            proxy_restart(router)
            proxy_on(router, "RAM")
            assert pod.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
    finally:
        # The next reload, as after a subscription's update, returns.
        router.run(f"{BACKEND.service} reload", timeout=PROXY_TIMEOUT)
        proxy_on(router, "data disk")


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
