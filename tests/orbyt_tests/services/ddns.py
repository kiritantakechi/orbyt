"""Dynamic DNS at the stand-in for Cloudflare (dynamic-dns D7, D8).

The image presets no service: the tests write the two the config push's
template holds, an A record from the WAN's IPv4 address and an AAAA
record from its IPv6 address, for one name in a zone of the stand-in's
account (``orbyt_tests.sandbox.cloudflare``). curl trusts the system's
certificate bundle alone, so each service names the sandbox's CA.
"""

import ipaddress
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from orbyt_tests.device.trust import CA_ON_ROUTER
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.cloudflare import Account, Record, Zone

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.cloudflare import RecordType
    from orbyt_tests.services.datapath import Online

# Tokens in the form Cloudflare's have, forty characters that URL
# encoding leaves as they are; the stand-in accepts whichever its
# account names.
TOKEN = "q3Zx_dynamic-dns-test-token-0123456789AB"  # noqa: S105 # the stand-in's
OTHER_TOKEN = "r7Yw_dynamic-dns-other-token-9876543210C"  # noqa: S105
ZONE = "example.com"
HOST = f"home.{ZONE}"
DOMAIN = f"home@{ZONE}"
# The services, each with its record's type and its interface.
SERVICES: dict[str, tuple[RecordType, str]] = {
    "wan4": ("A", "wan"),
    "wan6": ("AAAA", "wan6"),
}
# Addresses no WAN has: what the records hold before a service's first
# update, and what makes one due.
STALE: dict[RecordType, str] = {"A": "198.51.100.1", "AAAA": "2001:db8:dead::1"}
CONFIG = "/etc/config/ddns"
LOGS = "/var/log/ddns"
RUN = "/var/run/ddns"
UPDATE_TIMEOUT = 120


def account(token: str = TOKEN) -> Account:
    """Return the stand-in's account: a zone, two stale records."""
    records = tuple(
        Record(id=f"record-{kind}", type=kind, name=HOST, content=STALE[kind])
        for kind, _ in SERVICES.values()
    )
    return Account(token=token, zones=(Zone(id="zone-1", name=ZONE, records=records),))


def batch(token: str) -> str:
    """Return the uci batch of the two services, as the push writes it.

    They are on, with ``token`` and the sandbox's CA.
    """
    lines = []
    for name, (kind, interface) in SERVICES.items():
        options = {
            "service_name": "cloudflare.com-v4",
            "domain": DOMAIN,
            "lookup_host": HOST,
            "username": "Bearer",
            "password": token,
            "use_api_check": "1",
            "use_ipv6": "1" if kind == "AAAA" else "0",
            "interface": interface,
            "ip_source": "network",
            "ip_network": interface,
            "cacert": CA_ON_ROUTER,
            "enabled": "1",
        }
        lines.append(f"set ddns.{name}=service")
        lines += [f"set ddns.{name}.{o}='{value}'" for o, value in options.items()]
    return "\n".join(lines)


def commit(router: Router, lines: str) -> None:
    """Apply a uci batch to the router's ddns configuration."""
    router.run(f"uci -q batch <<'EOF'\n{lines}\nEOF\nuci commit ddns")


def updaters(router: Router) -> dict[str, int]:
    """Return the process id of each service's running updater."""
    listed = json.loads(router.run('ubus call service list \'{"name":"ddns"}\''))
    instances = cast("dict[str, Any]", listed.get("ddns", {}).get("instances", {}))
    return {
        name: int(state["pid"])
        for name, state in instances.items()
        if state.get("running")
    }


def status(router: Router) -> dict[str, dict[str, Any]]:
    """Return the services' state as LuCI's page asks for it."""
    shown = router.run("ubus call luci.ddns get_services_status")
    return cast("dict[str, dict[str, Any]]", json.loads(shown))


def wan_addresses(online: Online) -> dict[RecordType, str]:
    """Return the WAN's IPv4 and global IPv6 address, by record type."""
    status = json.loads(online.router.run("ubus call network.interface.wan6 status"))
    return {
        "A": online.wan_address,
        "AAAA": cast("str", status["ipv6-address"][0]["address"]),
    }


def same(one: str, other: str) -> bool:
    """Return whether two addresses are one, however each is written."""
    try:
        return ipaddress.ip_address(one) == ipaddress.ip_address(other)
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class Ddns:
    """The two services on the online router, and their account."""

    online: Online
    root: Path
    # The services the router had before any was configured.
    preset: tuple[str, ...]

    @property
    def router(self) -> Router:
        """The router the services run on."""
        return self.online.router

    def current(self) -> bool:
        """Return whether both records hold the WAN's addresses."""
        return all(
            same(cloudflare.content(self.root, HOST, kind), address)
            for kind, address in wan_addresses(self.online).items()
        )

    def wait_current(self) -> None:
        """Wait until both records hold the WAN's addresses."""
        until(
            self.current,
            timeout=UPDATE_TIMEOUT,
            what="records on the WAN's addresses",
            notes=lambda: [
                f"records: {cloudflare.account(self.root).zones[0].records}",
                f"updaters: {updaters(self.router)}",
            ],
        )

    def restart(self) -> None:
        """Restart the services; forget what the stand-in was asked.

        ``settled`` then tells when each has done its first round.
        """
        self.router.run(f"rm -f {RUN}/*.nextcheck")
        cloudflare.forget(self.root)
        self.router.run("/etc/init.d/ddns restart")

    def settled(self) -> bool:
        """Return whether each updater waits for its next check."""
        waiting = self.router.run(f"ls {RUN}").split()
        return all(f"{name}.nextcheck" in waiting for name in SERVICES)

    def wait_settled(self) -> None:
        """Wait until each updater has done its round and waits."""
        until(
            self.settled,
            timeout=UPDATE_TIMEOUT,
            what="updaters waiting for their next check",
        )
