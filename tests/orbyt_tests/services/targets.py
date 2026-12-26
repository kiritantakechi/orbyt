"""What the emulated internet's targets see of the traffic to them.

A probe server (``sandbox.netprobe``) answers with the address and port
it saw: a direct flow comes from the router, one through the proxy from
its node.
"""

import ipaddress
import json
import re
import subprocess
from typing import TYPE_CHECKING, Any

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.netprobe import HTTP_PORT
from orbyt_tests.sandbox.topology import DIRECT_TARGET, PROXIED_TARGET, PROXY
from orbyt_tests.services.proxy import PROXY_TIMEOUT

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online


def fetched(router: Router, address: str, command: str = "uclient-fetch") -> Any:  # noqa: ANN401 # JSON
    """Return what the target at ``address`` saw of the router's fetch.

    ``command`` fetches; the target answers with the address and port it
    saw the connection come from.
    """
    host = f"[{address}]" if ":" in address else address
    return json.loads(router.run(f"{command} -qO- http://{host}:{HTTP_PORT}/"))


def own_ipv6(router: Router) -> set[ipaddress.IPv6Address]:
    """Return the router's global IPv6 addresses.

    netifd's routes out each name a source prefix, the WAN's or the
    delegated one, so the kernel picks a source by RFC 6724's rules
    without an outgoing interface: the WAN's address or br-lan's.
    """
    shown = router.run("ip -6 -o addr show scope global")
    return {
        ipaddress.IPv6Address(address)
        for address in re.findall(r"\binet6 ([0-9a-f:]+)/", shown)
    }


def fetched_address(router: Router, address: str) -> str | None:
    """Return the address the target saw the router's fetch come from.

    None if the fetch failed.
    """
    try:
        return str(fetched(router, address)["address"])
    except subprocess.CalledProcessError:
        return None


def udp_answer(
    online: Online, target: str = DIRECT_TARGET[0], source_port: int | None = None
) -> str | None:
    """Return the address a new UDP flow to ``target`` left from.

    The flow comes from a LAN client's ``source_port``, any port without
    one. Return None without an answer.
    """
    options = () if source_port is None else ("--source-port", str(source_port))
    try:
        return str(online.client().probe("udp", target, *options)["address"])
    except subprocess.CalledProcessError:
        return None


def is_proxied(online: Online, node: str = PROXY[0]) -> bool:
    """Return whether the proxied target sees the address of ``node``.

    False while the backend refuses the connection: its proxy group has
    no node yet.
    """
    try:
        seen = online.client().probe("tcp", PROXIED_TARGET[0])
    except subprocess.CalledProcessError:
        return False
    return seen["address"] == node


def wait_proxied(online: Online, node: str = PROXY[0]) -> None:
    """Wait until the proxied target is reached through ``node``.

    The backend takes a reload's configuration once it has read it.
    """
    until(
        lambda: is_proxied(online, node),
        timeout=PROXY_TIMEOUT,
        what=f"the proxied target through the node at {node}",
    )
