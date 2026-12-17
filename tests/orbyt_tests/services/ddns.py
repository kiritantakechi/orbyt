"""Dynamic DNS at the stand-in for Cloudflare (dynamic-dns D7, D8).

The image presets no service: the tests write the two the config push's
template holds, an A record from the WAN's IPv4 address and an AAAA
record from its IPv6 address, for one name in a zone of the stand-in's
account (``orbyt_tests.sandbox.cloudflare``), on a router that trusts
the sandbox's CA.
"""

import ipaddress
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.cloudflare import Account, Record, Zone
from orbyt_tests.sandbox.internet import CLOUDFLARE_ZONE
from orbyt_tests.services import config

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.cloudflare import RecordType
    from orbyt_tests.services.datapath import Online

# Tokens in the form Cloudflare's have, forty characters that URL
# encoding leaves as they are; the stand-in accepts whichever its
# account names.
TOKEN = "q3Zx_dynamic-dns-test-token-0123456789AB"  # noqa: S105 # the stand-in's
OTHER_TOKEN = "r7Yw_dynamic-dns-other-token-9876543210C"  # noqa: S105
ZONE = CLOUDFLARE_ZONE
HOST = f"home.{ZONE}"
DOMAIN = f"home@{ZONE}"
# The template's services, each with its record's type.
SERVICES: frozendict[str, RecordType] = frozendict({"wan4": "A", "wan6": "AAAA"})
# Addresses no WAN has: what the records hold before a service's first
# update, and what makes one due.
STALE: frozendict[RecordType, str] = frozendict(
    {"A": "198.51.100.1", "AAAA": "2001:db8:dead::1"}
)
SERVICE = "ddns"
# The secret the template's services take, by its path in the secrets.
SECRET = "cloudflare.api_token"  # noqa: S105 # the secret's path
CONFIG = "/etc/config/ddns"
LOGS = "/var/log/ddns"
RUN = "/var/run/ddns"
# What an update has when something asked for it: long before an
# updater's next check, five minutes later at the earliest, and enough
# for a round on a loaded emulator (dynamic-dns-ifup D4).
UPDATE_TIMEOUT = 120


def account(token: str = TOKEN) -> Account:
    """Return the stand-in's account: a zone, two stale records."""
    records = tuple(
        Record(id=f"record-{kind}", type=kind, name=HOST, content=STALE[kind])
        for kind in SERVICES.values()
    )
    return Account(token=token, zones=(Zone(id="zone-1", name=ZONE, records=records),))


def named(template: str) -> str:
    """Return the push's template as an operator fills it in.

    The records are named and the services on.
    """
    filled = (
        template.replace("host@example.com", DOMAIN)
        .replace("host.example.com", HOST)
        .replace("enabled='0'", "enabled='1'")
    )
    if filled.count("enabled='1'") != len(SERVICES):
        msg = f"the template holds other services than {sorted(SERVICES)}"
        raise LookupError(msg)
    return filled


def batch(token: str) -> str:
    """Return the uci batch of the two services, as the push writes it.

    It is the skeleton's template, filled in (``named``) with ``token``
    as the secret.
    """
    return config.batch(named(config.skeleton(SERVICE)), {SECRET: token})


def updaters(router: Router) -> dict[str, int]:
    """Return the process id of each service's running updater."""
    return router.pids(SERVICE)


def status(router: Router) -> dict[str, JSONObject]:
    """Return the services' state as LuCI's page asks for it."""
    shown = router.run("ubus call luci.ddns get_services_status")
    return cast("dict[str, JSONObject]", json.loads(shown))


def wan_addresses(online: Online) -> dict[RecordType, str]:
    """Return the WAN's IPv4 and global IPv6 address, by record type."""
    status = json.loads(online.router.run("ubus call network.interface.wan6 status"))
    return {
        "A": online.wan_address,
        "AAAA": cast("str", status["ipv6-address"][0]["address"]),
    }


def is_same(one: str, other: str) -> bool:
    """Return whether two addresses are one, however each is written."""
    try:
        return ipaddress.ip_address(one) == ipaddress.ip_address(other)
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class DDNS:
    """The two services on the online router, and their account."""

    online: Online
    root: Path
    # The services the router had before any was configured.
    preset: tuple[str, ...]

    @property
    def router(self) -> Router:
        """The router the services run on."""
        return self.online.router

    def is_current(self) -> bool:
        """Return whether both records hold the WAN's addresses."""
        return all(
            is_same(cloudflare.content(self.root, HOST, kind), address)
            for kind, address in wan_addresses(self.online).items()
        )

    def notes(self) -> list[str]:
        """Return what tells why a record is not on the WAN's address.

        The records, the running updaters and the end of each service's
        own log.
        """
        logs = self.router.run(f"tail -n 30 {LOGS}/*.log 2>&1 || true")
        return [
            f"records: {cloudflare.account(self.root).zones[0].records}",
            f"updaters: {updaters(self.router)}",
            f"logs:\n{logs}",
        ]

    def wait_current(self) -> None:
        """Wait until both records hold the WAN's addresses."""
        until(
            self.is_current,
            timeout=UPDATE_TIMEOUT,
            what="records on the WAN's addresses",
            notes=self.notes,
        )

    def restart(self) -> None:
        """Restart the services; forget what the stand-in was asked.

        ``is_settled`` then tells when each has done its first round.
        """
        self.router.run(f"rm -f {RUN}/*.nextcheck")
        cloudflare.forget(self.root)
        self.router.run("/etc/init.d/ddns restart")

    def is_settled(self) -> bool:
        """Return whether each updater waits for its next check.

        Each service's mark is tested by its name, not looked for in a
        listing: busybox's ls fails when a file goes between its reading
        the directory and its looking at each entry, as an updater's
        ``<service>.dat`` does when the updater exits (a reload, a
        restart).
        """
        marks = " && ".join(f"[ -e {RUN}/{name}.nextcheck ]" for name in SERVICES)
        return self.router.returncode(marks) == 0

    def wait_settled(self) -> None:
        """Wait until each updater has done its round and waits."""
        until(
            self.is_settled,
            timeout=UPDATE_TIMEOUT,
            what="updaters waiting for their next check",
            notes=self.notes,
        )
