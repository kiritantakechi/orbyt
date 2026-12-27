"""SMB file-sharing helpers and LAN discovery probes (WSD and mDNS).

Windows clients discover shares over WS-Discovery while Apple clients
query ``_smb._tcp.local`` over mDNS; ``orbyt-discover`` answers both.
"""

from typing import TYPE_CHECKING, cast

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Callable

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.net import Netns

SERVICE = "ksmbd"
TIMEOUT = 60
# What the disk's return sets off, for procd to run one at a time: the
# restarts of the services on it among them.
QUEUE_TIMEOUT = 180
# The directory of the image's share.
DIRECTORY = "/mnt/data/shares"
# What Apple devices look for.
APPLE_SERVICE = "_smb._tcp.local"
# The LAN client's port, where it looks for the router.
CLIENT_PORT = "eth0"


def state(router: Router) -> str:
    """Return what the router shows of the service and its disk."""
    commands = (
        "grep ' /mnt/data ' /proc/mounts",
        "grep -w ksmbd /proc/modules",
        "pidof ksmbd.mountd",
        "logread -e ksmbd | tail -n 20",
        # procd runs one trigger command at a time: one that hangs holds
        # up the rest.
        "ubus call service trigger_commands",
        'ubus call service list \'{"name": "ksmbd", "verbose": true}\'',
    )
    return router.run(
        "; ".join(f"echo '$ {command}'; {command}" for command in commands) + "; true"
    )


def wait(
    router: Router,
    probe: Callable[[], object],
    *,
    timeout: float = TIMEOUT,
    what: str,
) -> None:
    """Wait for ``probe``; if it times out, show the service's state."""
    until(probe, timeout=timeout, what=what, notes=lambda: [state(router)])


def wait_queue_empty(router: Router) -> None:
    """Wait until procd has run every trigger command it was given."""
    until(
        lambda: not router.trigger_commands(),
        timeout=QUEUE_TIMEOUT,
        what="procd's trigger commands run",
    )


def windows_finds(client: Netns) -> list[dict[str, object]]:
    """Return the endpoints ``client`` finds by a probe for devices."""
    found = client.probe("wsd", CLIENT_PORT)["endpoints"]
    return cast("list[dict[str, object]]", found)


def apple_finds(
    client: Netns, name: str = APPLE_SERVICE, kind: str = "PTR"
) -> dict[str, list[str]]:
    """Return what ``client`` gets by mDNS of ``name``, by responder."""
    found = client.probe("mdns", CLIENT_PORT, name, "--type", kind)["responders"]
    return cast("dict[str, list[str]]", found)
