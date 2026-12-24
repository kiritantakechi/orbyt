"""Fixtures of the file sharing tests: the data disk, shared.

The topics act on one state: the shares up for the test's user, and
procd with nothing left to run.
"""

import shlex
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.poll import until
from orbyt_tests.services import smb

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk
    from orbyt_tests.services.online import Online

SMB_USER = ("smbuser", "smb-secret-1")
# What the disk's return sets off, for procd to run one at a time: the
# restarts of the services on it among them.
QUEUE_TIMEOUT = 180


@pytest.fixture(scope="module")
def smb_user(data_disk: Disk, module_router: Router) -> tuple[str, str]:
    """Add a share user, a system account without a login.

    Return its name and its SMB password.
    """
    del data_disk  # the share is on it
    user, password = SMB_USER
    module_router.run(
        f"echo '{user}:x:1000:1000::/var:/bin/false' >>/etc/passwd"
        f" && echo '{user}:x:1000:' >>/etc/group"
        f" && ksmbd.adduser -a -p {shlex.quote(password)} {user}"
        " && /etc/init.d/ksmbd restart"
    )
    # The daemon comes before the kernel server listens: wait for both.
    until(
        lambda: (
            module_router.returncode("pidof ksmbd.mountd >/dev/null") == 0
            and module_router.run("ss -Htln 'sport = :445'") != ""
        ),
        timeout=smb.TIMEOUT,
        what="ksmbd listening",
    )
    return SMB_USER


def _wait_queue_empty(router: Router) -> None:
    """Wait until procd has run every trigger command it was given."""
    until(
        lambda: not router.trigger_commands(),
        timeout=QUEUE_TIMEOUT,
        what="procd's trigger commands run",
    )


@pytest.fixture(scope="module")
def sharing(online: Online, smb_user: tuple[str, str]) -> Online:
    """Return the router online, sharing the data disk with the user.

    procd has run what the setup set off.
    """
    del smb_user  # added for the module
    _wait_queue_empty(online.router)
    return online


@pytest.fixture(autouse=True)
def settled(sharing: Online) -> Iterator[None]:
    """Leave procd with nothing to run after each test.

    What a test set off, procd has run before the next test starts,
    which can then act on what comes next (test-hygiene D4).
    """
    yield
    _wait_queue_empty(sharing.router)
