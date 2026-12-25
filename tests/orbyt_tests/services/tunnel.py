"""A Cloudflare Tunnel's connector, as far as its dial.

(cloudflare-tunnel D8, D9)

The image presets no tunnel: the tests write the one the config push's
template holds, with a token of the form Cloudflare's have, and watch
the stand-in for Cloudflare's edge on the emulated internet
(``orbyt_tests.sandbox.cloudflare_edge``), which records who dials it
and answers nothing. What a tunnel carries once the edge has answered is
not the router's to show.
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
# The secret the template's tunnel takes, by its path in the secrets.
SECRET = "cloudflare.tunnel_token"  # noqa: S105 # the secret's path
# The variable the connector reads its token from.
TOKEN_VARIABLE = "TUNNEL_TOKEN"  # noqa: S105 # the variable's name
# The connector under emulation: its start, the edge's names looked up,
# the first dial.
DIAL_TIMEOUT = 120
# As it starts, the connector also checks how the edge can be reached,
# beside its first dial: by QUIC, which looks like the dial, and by TLS,
# where it asks for this name.
CHECKED_NAME = "probe.cftunnel.com"
STOP_TIMEOUT = 30
# The domain of the edge's names, and the router's dnsmasq told to
# answer it itself, with nothing: no name under it resolves.
EDGE_DOMAIN = "argotunnel.com"
UNRESOLVED = f"dhcp.@dnsmasq[0].server='/{EDGE_DOMAIN}/'"
# How often procd starts an instance again, by default, when each run
# ends within the hour: the sixth end is its last.
DEFAULT_RESPAWNS = 6
# A connector that cannot resolve the edge ends after its checks and its
# lookups, the fallback's among them, and starts again five seconds
# later: the time for more ends than the default allows, emulated.
OUTAGE_TIMEOUT = 900


def token(secret: int) -> str:
    """Return a tunnel token in Cloudflare's form.

    The base64 of a JSON object with the account's tag, the tunnel's id
    and the tunnel's secret, itself base64; ``secret`` tells one token
    from another.
    """
    fields = {
        "a": f"{0x0123456789ABCDEF0123456789ABCDEF:032x}",
        "t": "5c5f8f8e-0d53-4c0b-9a3e-7e6f1b2c3d4e",
        "s": base64.b64encode(bytes([secret]) * 32).decode(),
    }
    return base64.b64encode(json.dumps(fields).encode()).decode()


TOKEN = token(1)
OTHER_TOKEN = token(2)


def named(template: str) -> str:
    """Return the push's template as an operator fills it in: on."""
    filled = template.replace("enabled='0'", "enabled='1'")
    if filled.count("enabled='1'") != 1:
        msg = "the template holds something else than one tunnel, off"
        raise LookupError(msg)
    return filled


def batch(secret: str, *more: str) -> str:
    """Return the tunnel's uci batch, as the push writes it.

    It is the skeleton's template, filled in (``named``) with ``secret``
    as the token, and ``more`` lines after it.
    """
    return config.batch(named(config.skeleton(SERVICE)), {SECRET: secret}, *more)


def connector(router: Router) -> int | None:
    """Return the process id of the running connector, if one runs.

    procd holds the jail's process; the connector is its child
    (service-privileges D1).
    """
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
