"""What runs from the data disk, as the disk comes and goes.

The app Pod, the shares and the persistent log start once the data disk
is mounted and end with it. A disk pulled out in use has first written
out what it would lose.
"""

from typing import TYPE_CHECKING

from orbyt_tests.device.storage import (
    MOUNT,
    PLUG_TIMEOUT,
    mount_options,
    removed,
    wait_mounted,
)
from orbyt_tests.model.poll import until
from orbyt_tests.services import app

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk

# The persistent log.
LOG = f"{MOUNT}/logs/messages"
# How long the commands that a disk's removal and return queue in procd
# take to run, every service's, one at a time.
TRIGGERS_TIMEOUT = 600
# How long the app may take to answer once its container runs.
PAGE_TIMEOUT = 30


def running(router: Router) -> dict[str, bool]:
    """Return which of the services on the data disk run.

    Asking podman itself would have it create its storage wherever the
    data disk is not: a running container is a conmon.
    """
    return {
        "containers": router.returncode("pidof conmon >/dev/null") == 0,
        "file sharing": router.returncode("pidof ksmbd.mountd >/dev/null") == 0,
        "persistent log": router.returncode(f"test -e {LOG}") == 0,
    }


def wait_pod(router: Router) -> None:
    """Wait until the app Pod runs from the data disk as mounted now.

    The container service has then acted on the disk's last removal and
    return: a Pod that runs before it has is about to end.
    """
    until(
        lambda: not router.triggered(app.SERVICE),
        timeout=TRIGGERS_TIMEOUT,
        what="the container service's trigger commands run",
    )
    app.wait_running(router)


def pull_out(router: Router, disk: Disk) -> None:
    """Pull the data disk out in use; return once it is unmounted.

    What was not written to it yet is written out first.
    """
    router.run("sync")
    disk.unplug()
    removed(router, disk)
    until(
        lambda: mount_options(router) is None,
        timeout=PLUG_TIMEOUT,
        what=f"{MOUNT} unmounted",
    )


def plug_in(router: Router, disk: Disk) -> None:
    """Plug the data disk in; return once the app Pod serves from it.

    Its page is on the disk, gone from a Pod left on the mount before.
    """
    disk.plug(1)
    wait_mounted(router)
    wait_pod(router)
    page = f"uclient-fetch -q -T 5 -O - http://{app.ADDRESS}/ | grep -qx {app.POD}"
    until(
        lambda: router.returncode(page) == 0,
        timeout=PAGE_TIMEOUT,
        what="the app's page",
    )
