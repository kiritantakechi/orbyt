"""The privileges the router's daemons run with.

procd runs a service it jails as the child of its jail, ujail, whose
process id is the one procd holds for the instance: the service's own
process is the jail's child (service-privileges D1).
"""

from typing import TYPE_CHECKING

from orbyt_tests.model.privileges import Privileges

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router


def privileges(router: Router, pid: int) -> Privileges:
    """Return the privileges of the router's process ``pid``."""
    return Privileges.parse(router.run(f"cat /proc/{pid}/status"))


def jailed(router: Router, jail: int) -> int | None:
    """Return the process the jail ``jail`` runs, if one runs yet."""
    children = router.run(f"pgrep -P {jail} || true").split()
    return int(children[0]) if children else None


def user_id(router: Router, user: str) -> int:
    """Return the router's user id of ``user``."""
    return int(router.run(f"id -u {user}"))
