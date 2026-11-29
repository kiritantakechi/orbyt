"""Port mapping on the router: miniupnpd, and a LAN host that asks.

The clients ask from a LAN client's namespace as a console or a
file-sharing program does (``orbyt_tests.sandbox.portmap``); the
emulated internet then dials the WAN's address. The helpers turn port
mapping on as an administrator does, with the one setting the sandbox
needs: its WAN addresses are documentation ranges, which the daemon
takes for a NAT's own and gives no mapping on (upnp-pcp D6).
"""

import json
import subprocess
import sys
from typing import TYPE_CHECKING, cast

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.sandbox.netprobe import Seen
    from orbyt_tests.services.datapath import Online

SERVICE = "miniupnpd"
CONFIG = "upnpd"
# The daemon's HTTP port, where its description and control are.
HTTP_PORT = 5000
# UPnP's error for a request the daemon's rules do not allow.
NOT_AUTHORIZED = 606
STARTED_TIMEOUT = 60
CARRIED_TIMEOUT = 90
LIST = f'ubus call service list \'{{"name":"{SERVICE}"}}\''
# The mappings' rules, one a line.
RULES = "nft list chain inet fw4 upnp_prerouting | grep -c dnat || true"
LEASES = "/var/run/miniupnpd.leases /var/run/miniupnpd.leases6"
ENABLE = (
    f"uci set {CONFIG}.config.enabled=1"
    f" && uci set {CONFIG}.config.ext_allow_private_ipv4=1"
    f" && uci commit {CONFIG} && reload_config"
)
DISABLE = (
    f"uci set {CONFIG}.config.enabled=0"
    f" && uci delete {CONFIG}.config.ext_allow_private_ipv4"
    f" && uci commit {CONFIG} && reload_config"
)


def ask(client: Netns, *args: str) -> Seen:
    """Run a port-mapping client in ``client``; return its answer."""
    answer = client.run(
        sys.executable, "-m", "orbyt_tests.sandbox.portmap", *args, timeout=60
    )
    return cast("Seen", json.loads(answer))


def daemon(router: Router) -> int | None:
    """Return the running daemon's process id, if one runs."""
    listed = json.loads(router.run(LIST)).get(SERVICE, {}).get("instances", {})
    for instance in cast("dict[str, dict[str, object]]", listed).values():
        if instance.get("running"):
            return cast("int", instance["pid"])
    return None


def rules(router: Router) -> int:
    """Return how many mappings the firewall holds rules for."""
    return int(router.run(RULES).strip() or 0)


def enable(router: Router) -> None:
    """Turn port mapping on and wait for the daemon."""
    router.run(ENABLE)
    until(
        lambda: daemon(router) is not None,
        timeout=STARTED_TIMEOUT,
        what="the mapping daemon running",
        notes=lambda: [router.run(f"logread -e {SERVICE} | tail -n 20")],
    )


def disable(router: Router) -> None:
    """Turn port mapping off again, its leases forgotten."""
    router.run(DISABLE)
    until(
        lambda: daemon(router) is None,
        timeout=STARTED_TIMEOUT,
        what="the mapping daemon gone",
    )
    router.run(f"rm -f {LEASES}")


def dialed(online: Online, port: int, *, address: str = "") -> object:
    """Return what the internet gets at a TCP port of the WAN's address.

    Or of ``address``: "accepted", "refused" or "unanswered".
    """
    return online.network["inet"].probe(
        "connect", address or online.wan_address, "--port", str(port)
    )["connection"]


def reached(online: Online, port: int, *, protocol: str = "tcp") -> Seen:
    """Reach the LAN host's server through a mapped port.

    Return what the server saw of the internet's host, and for UDP
    where its answer came from.
    """
    return online.network["inet"].probe(
        protocol, online.wan_address, "--port", str(port)
    )


def wait_carried(online: Online, port: int) -> None:
    """Wait until the internet's connection to a mapped port arrives."""

    def carried() -> bool:
        try:
            return dialed(online, port) == "accepted"
        except subprocess.CalledProcessError:
            return False

    until(
        carried,
        timeout=CARRIED_TIMEOUT,
        what=f"a connection through port {port}",
        notes=lambda: [
            online.router.run("nft list chain inet fw4 upnp_prerouting"),
            online.router.run(f"logread -e {SERVICE} | tail -n 20"),
        ],
    )
