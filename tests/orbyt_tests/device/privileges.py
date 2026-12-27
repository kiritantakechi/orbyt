"""Process credentials and ujail child discovery on the router.

When ``procd`` runs a jailed service, the instance PID tracked by
``procd`` belongs to ``ujail`` and the daemon itself runs as ``ujail``'s
child process.
"""

from typing import TYPE_CHECKING

from orbyt_tests.model.poll import until
from orbyt_tests.model.privileges import Privileges

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router

# Maximum wait for ujail to spawn its jailed child daemon.
DAEMON_TIMEOUT = 10


def privileges(router: Router, pid: int) -> Privileges:
    """Return parsed ``/proc/<pid>/status`` privileges."""
    return Privileges.parse(router.run(f"cat /proc/{pid}/status"))


def jailed(router: Router, jail: int) -> int | None:
    """Return the child PID running inside ``ujail`` ``jail``."""
    children = router.run(f"pgrep -P {jail} || true").split()
    return int(children[0]) if children else None


def daemon(router: Router, service: str) -> int:
    """Return the jailed child PID of ``service``'s single instance.

    Resolves through ``ujail``'s child relationship rather than
    ``pidof``, which also matches multi-call binaries such as the
    ``tailscale`` CLI sharing an executable with ``tailscaled``.
    """
    (jail,) = router.pids(service).values()
    return until(
        lambda: jailed(router, jail), timeout=DAEMON_TIMEOUT, what=f"{service}'s daemon"
    )


def user_id(router: Router, user: str) -> int:
    """Return the numeric UID of ``user`` on ``router``."""
    return int(router.run(f"id -u {user}"))
