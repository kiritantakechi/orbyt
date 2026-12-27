"""Cloudflare Tunnel connector (``cloudflared``) config and dial checks.

Configures ``cloudflared`` from the ``config-push`` template using a
structured Cloudflare tunnel token and verifies outbound QUIC/TLS dials
recorded by the sandbox edge stand-in
(``orbyt_tests.sandbox.cloudflare_edge``).
"""

import base64
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.device.privileges import jailed
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare_edge
from orbyt_tests.services import config

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.cloudflare_edge import Contact
    from orbyt_tests.services.online import Online

CONFIG = "/etc/config/cloudflared"
SERVICE = "cloudflared"
# Secret key path referenced by the cloudflared UCI template.
SECRET = "cloudflare.tunnel_token"  # noqa: S105 # secret key path
# Environment variable carrying the tunnel token into cloudflared.
TOKEN_VARIABLE = "TUNNEL_TOKEN"  # noqa: S105 # env var name
# Maximum wait for connector startup, SRV lookup, and first edge dial.
DIAL_TIMEOUT = 120
# SNI hostname probed by cloudflared's startup connectivity check.
CHECKED_NAME = "probe.cftunnel.com"
STOP_TIMEOUT = 30
# Edge DNS domain and dnsmasq override returning NXDOMAIN to simulate an
# upstream DNS outage.
EDGE_DOMAIN = "argotunnel.com"
UNRESOLVED = f"dhcp.@dnsmasq[0].server='/{EDGE_DOMAIN}/'"
# Default procd respawn threshold before giving up within one hour.
DEFAULT_RESPAWNS = 6
# Budget covering more than DEFAULT_RESPAWNS failure cycles under TCG.
OUTAGE_TIMEOUT = 900


def token(secret: int) -> str:
    """Return a Cloudflare tunnel token keyed by ``secret``."""
    fields = {
        "a": f"{0x0123456789ABCDEF0123456789ABCDEF:032x}",
        "t": "5c5f8f8e-0d53-4c0b-9a3e-7e6f1b2c3d4e",
        "s": base64.b64encode(bytes([secret]) * 32).decode(),
    }
    return base64.b64encode(json.dumps(fields).encode()).decode()


TOKEN = token(1)
OTHER_TOKEN = token(2)


def named(template: str) -> str:
    """Enable the tunnel section in the ``config-push`` ``template``."""
    filled = template.replace("enabled='0'", "enabled='1'")
    if filled.count("enabled='1'") != 1:
        msg = "the template holds something else than one tunnel, off"
        raise LookupError(msg)
    return filled


def batch(secret: str, *more: str) -> str:
    """Render the ``cloudflared`` UCI batch using ``secret``."""
    return config.batch(named(config.skeleton(SERVICE)), {SECRET: secret}, *more)


def connector(router: Router) -> int | None:
    """Return the jailed ``cloudflared`` PID, or None if stopped."""
    jail = next(iter(router.pids(SERVICE).values()), None)
    return None if jail is None else jailed(router, jail)


def respawns(router: Router) -> int:
    """Return how often procd started an ended connector again."""
    return max(
        (instance.respawns for instance in router.instances(SERVICE).values()),
        default=0,
    )


def environment(router: Router, pid: int) -> dict[str, str]:
    """Return the environment of the process ``pid``, as root."""
    shown = router.run(f"tr '\\0' '\\n' </proc/{pid}/environ")
    return dict(line.split("=", 1) for line in shown.splitlines() if "=" in line)


def replaced(router: Router, old: int | None) -> int:
    """Wait for a connector other than ``old``; return its id."""
    until(
        lambda: connector(router) not in {None, old},
        timeout=DIAL_TIMEOUT,
        what="another connector running",
        notes=lambda: [router.log(SERVICE)],
    )
    pid = connector(router)
    if pid is None:
        msg = "the connector that ran is gone again"
        raise LookupError(msg)
    return pid


@dataclass(frozen=True, slots=True)
class Preset:
    """The tunnel as the image starts with it."""

    enabled: str
    token: str
    connector: int | None
    dials: tuple[Contact, ...]
    # What the internet gets at the router's ports, by port.
    refused: dict[int, object]


@dataclass(frozen=True, slots=True)
class Tunnel:
    """The tunnel on the online router, and the edge it dials."""

    online: Online
    root: Path
    preset: Preset
    # The dials of the edge once the tunnel was configured.
    dialed: tuple[Contact, ...]

    @property
    def router(self) -> Router:
        """The router the connector runs on."""
        return self.online.router

    def dials(self, peer: str | None = None) -> list[Contact]:
        """Return the dials of ``peer``, or of the WAN, at the edge."""
        source = self.online.wan_address if peer is None else peer
        return [
            contact
            for contact in cloudflare_edge.contacts(self.root)
            if contact.peer == source and contact.server_name != CHECKED_NAME
        ]

    def wait_dialed(self) -> None:
        """Wait until the edge is dialed from the WAN's address."""
        until(
            self.dials,
            timeout=DIAL_TIMEOUT,
            what="dial of Cloudflare's edge from the WAN's address",
            notes=lambda: [
                f"contacts: {cloudflare_edge.contacts(self.root)}",
                f"connector: {connector(self.router)}",
                self.router.log(SERVICE),
            ],
        )

    def wait_replaced(self, old: int | None) -> int:
        """Wait for a connector other than ``old``; return its id."""
        return replaced(self.router, old)
