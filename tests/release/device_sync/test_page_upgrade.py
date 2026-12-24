"""release/device-sync: an upgrade from LuCI's page.

It leaves the router in the other slot without its trust in the tests'
CA, so no other test shares its router.
"""

from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.ab import other, slot, wait_confirmed
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.storage import wait_mounted

if TYPE_CHECKING:
    from orbyt_tests.services.sync import Releases

CAPABILITY = "release/device-sync"
# How long an upgrade from the page may take to write the slot and boot
# it.
UPGRADE_TIMEOUT = 900


@spec(CAPABILITY, "The local repository in the web interface", "Upgrade from the page")
def test_an_upgrade_from_the_page(repository: Releases) -> None:
    router = repository.router
    repository.synced()
    running = slot(router)
    previous_boot = router.boot_id()
    assert page_answer(router, LUCI_ORBYT, "release_upgrade", {"keep": True}) == {
        "ok": True
    }
    router.wait_rebooted(previous_boot, timeout=UPGRADE_TIMEOUT)
    repository.online.reconnected()
    wait_mounted(router)
    assert slot(router) == other(running)
    # Confirmed after its trial: the upgrade booted it on trial.
    wait_confirmed(router, other(running))
