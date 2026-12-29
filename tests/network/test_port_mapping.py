"""network/port-mapping: ports opened on a LAN host's request.

The module's router has port mapping turned on, as an administrator
turns it on, and one LAN client runs the probe's server. That client
asks for ports as hosts do, by UPnP IGD, NAT-PMP and PCP, and the
emulated internet dials the WAN's address. Each test maps public ports
of its own; the module turns port mapping off again at its end.
"""

import ipaddress
import json
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

import pytest

from orbyt_tests import spec
from orbyt_tests.device.browser import DESKTOP, DRAW_TIMEOUT, session
from orbyt_tests.device.pages import longer_server_calls, page_answer
from orbyt_tests.device.router import NULL_SESSION
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.netprobe import HTTP_PORT, PORT
from orbyt_tests.sandbox.topology import DIRECT_TARGET, INET_GATEWAY
from orbyt_tests.services import mapping

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.sandbox.netprobe import Seen
    from orbyt_tests.services.online import Online

CAPABILITY = "network/port-mapping"
# The network the emulated internet's hosts are in.
INTERNET = ipaddress.ip_network(f"{INET_GATEWAY[0]}/24", strict=False)
OPTION = f"uci -q get {mapping.CONFIG}"
# The public ports a LAN host may ask for, as the image's first boot
# wrote them around einat's range, and a port of that range.
ALLOWED = ("1024-19999", "30000-65535", "0-65535")
NAT_PORT = 25000
MENU = "/usr/share/luci/menu.d/luci-app-upnp.json"
VIEW = "/www/luci-static/resources/view/upnp/upnp.js"
# LuCI's Simplified Chinese catalogue of the page.
CATALOGUE = "/usr/lib/lua/luci/i18n/upnp.zh-cn.lmo"
LUCI_UPNP = "luci.upnp"
LEASE_FILE = "uci -q get upnpd.config.upnp_lease_file"
XSS_DESCRIPTION = "<img src=x onerror=1>"
INCLUDE = "uci -q get firewall.miniupnpd"


@dataclass(frozen=True, slots=True)
class Mapper:
    """Port mapping on the online router, and the host that asks."""

    online: Online
    # The image's state before the module turned port mapping on.
    enabled: str
    daemon: int | None
    found: Seen
    answered: Seen

    @property
    def host(self) -> Netns:
        """The LAN client that asks, and runs the probe's server."""
        return self.online.client()

    @property
    def own(self) -> str:
        """That client's IPv4 address."""
        return self.online.addresses()[0]

    def add(
        self,
        external: int,
        *,
        protocol: str = "tcp",
        to: str = "",
        description: str = "orbyt test",
    ) -> Seen:
        """Ask by UPnP for a public port to the server's."""
        return mapping.ask(
            self.host,
            "igd-add",
            *("--protocol", protocol, "--external", str(external)),
            *("--internal", str(PORT), "--client", to or self.own),
            *("--description", description),
        )


@pytest.fixture(scope="module")
def mapper(online: Online) -> Iterator[Mapper]:
    """Turn port mapping on for the module; the host runs a server."""
    router, host = online.router, online.client()
    before = Mapper(
        online,
        enabled=router.run(f"{OPTION}.config.enabled").strip(),
        daemon=mapping.daemon(router),
        found=mapping.ask(host, "igd-find"),
        answered=mapping.ask(host, "natpmp-address", router.address),
    )
    mapping.enable(router)
    server = host.spawn(sys.executable, "-m", "orbyt_tests.sandbox.netprobe", "serve")
    try:
        until(
            lambda: host.run("ss", "-Hltn", f"sport = :{PORT}"),
            timeout=10,
            what="the host's server",
        )
        yield before
    finally:
        server.terminate()
        server.wait()
        mapping.disable(router)


@spec(CAPABILITY, "No port mapping until enabled", "A fresh install")
def test_a_fresh_install_maps_nothing(mapper: Mapper) -> None:
    assert mapper.enabled == "0"
    assert mapper.daemon is None
    assert mapper.found == {}
    assert mapper.answered == {"answered": False}


@spec(CAPABILITY, "A LAN host maps a port for itself", "Mapped by UPnP")
def test_a_port_mapped_by_upnp_reaches_the_host(mapper: Mapper) -> None:
    online = mapper.online
    assert mapper.add(40000)["status"] == 200
    address = mapping.ask(mapper.host, "igd-address")
    assert address["NewExternalIPAddress"] == online.wan_address
    seen = mapping.reached(online, 40000)
    # The host sees who dialed, not the router.
    assert ipaddress.ip_address(str(seen["address"])) in INTERNET


@spec(CAPABILITY, "A LAN host maps a port for itself", "Mapped by NAT-PMP")
def test_a_port_mapped_by_nat_pmp_reaches_the_host(mapper: Mapper) -> None:
    online = mapper.online
    given = mapping.ask(
        mapper.host,
        *("natpmp-map", online.router.address, "--protocol", "udp"),
        *("--internal", str(PORT), "--external", "40001"),
    )
    assert (given["result"], given["external"]) == (0, 40001), given
    known = mapping.ask(mapper.host, "natpmp-address", online.router.address)
    assert known["address"] == online.wan_address
    seen = mapping.reached(online, 40001, protocol="udp")
    assert ipaddress.ip_address(str(seen["address"])) in INTERNET
    assert seen["from"] == online.wan_address


@spec(CAPABILITY, "A LAN host maps a port for itself", "Mapped by PCP")
def test_a_port_mapped_by_pcp_reaches_the_host(mapper: Mapper) -> None:
    online = mapper.online
    given = mapping.ask(
        mapper.host,
        *("pcp-map", online.router.address, "--protocol", "tcp"),
        *("--internal", str(PORT), "--external", "40002"),
    )
    assert (given["result"], given["external"]) == (0, 40002), given
    assert (given["own"], given["address"]) == (True, online.wan_address)
    seen = mapping.reached(online, 40002)
    assert ipaddress.ip_address(str(seen["address"])) in INTERNET


@spec(CAPABILITY, "A LAN host maps a port for itself", "Removed again")
def test_a_removed_mapping_closes_its_port(mapper: Mapper) -> None:
    online = mapper.online
    assert mapper.add(40003)["status"] == 200
    assert mapping.dialed(online, 40003) == "accepted"
    removed = mapping.ask(
        mapper.host, "igd-delete", "--protocol", "tcp", "--external", "40003"
    )
    assert removed["status"] == 200
    assert mapping.dialed(online, 40003) != "accepted"


@spec(CAPABILITY, "A LAN host maps a port for itself", "For another host")
def test_a_host_maps_for_itself_alone(mapper: Mapper) -> None:
    online = mapper.online
    before = mapping.rules(online.router)
    refused = mapper.add(40004, to=online.addresses("client-b")[0])
    assert (refused["status"], refused["error"]) == (500, mapping.NOT_AUTHORIZED)
    assert mapping.rules(online.router) == before


@spec(
    CAPABILITY, "Mapped ports stay clear of the NAT's own", "A port of the NAT's range"
)
def test_a_port_of_einat_s_range_is_not_given(mapper: Mapper) -> None:
    online, router = mapper.online, mapper.online.router
    # The rules the first boot wrote around einat's range.
    assert router.run(f"{OPTION}.@perm_rule[0].ext_ports").strip() == ALLOWED[0]
    assert router.run(f"{OPTION}.@perm_rule[1].ext_ports").strip() == ALLOWED[1]
    assert router.run(f"{OPTION}.@perm_rule[2].action").strip() == "deny"
    assert NAT_PORT in range(
        *map(int, router.run("uci get einat.config.ports").split("-"))
    )
    refused = mapper.add(NAT_PORT)
    assert (refused["status"], refused["error"]) == (500, mapping.NOT_AUTHORIZED)
    # A low port is refused as the package has it.
    assert mapper.add(443)["error"] == mapping.NOT_AUTHORIZED
    # einat translates as before.
    assert (
        online.client().probe("tcp", DIRECT_TARGET[0])["address"] == online.wan_address
    )


@spec(CAPABILITY, "An IPv6 host opens a port of its own", "A pinhole by PCP")
def test_a_pinhole_by_pcp_lets_a_port_in(mapper: Mapper) -> None:
    online = mapper.online
    own = online.addresses()[1]
    assert mapping.dialed(online, PORT, address=own) != "accepted"
    given = mapping.ask(
        mapper.host,
        *("pcp-map", online.router_addresses()[1], "--protocol", "tcp"),
        *("--internal", str(PORT), "--external", str(PORT)),
    )
    assert (given["result"], given["address"]) == (0, own), given
    assert mapping.dialed(online, PORT, address=own) == "accepted"
    # The host's other port stays closed.
    assert mapping.dialed(online, HTTP_PORT, address=own) != "accepted"


@spec(CAPABILITY, "An IPv6 host opens a port of its own", "A low port by PCP")
def test_a_pinhole_below_1024_is_refused(mapper: Mapper) -> None:
    online = mapper.online
    own = online.addresses()[1]
    # The host serves HTTP_PORT, below 1024, on its IPv6 address too.
    refused = mapping.ask(
        mapper.host,
        *("pcp-map", online.router_addresses()[1], "--protocol", "tcp"),
        *("--internal", str(HTTP_PORT), "--external", str(HTTP_PORT)),
    )
    assert refused["result"] == mapping.PCP_NOT_AUTHORIZED, refused
    assert mapping.dialed(online, HTTP_PORT, address=own) != "accepted"


@spec(CAPABILITY, "Asked from the LAN alone", "From the WAN")
def test_the_internet_cannot_ask(mapper: Mapper) -> None:
    online = mapper.online
    assert mapping.dialed(online, mapping.HTTP_PORT) == "refused"
    inet = online.network["inet"]
    assert mapping.ask(inet, "natpmp-address", online.wan_address) == {
        "answered": False
    }


@spec(
    CAPABILITY,
    "Mappings outlast firewall reloads and redials",
    "After a firewall reload",
)
def test_a_mapping_outlasts_a_firewall_reload(mapper: Mapper) -> None:
    online, router = mapper.online, mapper.online.router
    # The second renewed, the first keeps its lease, though its port
    # begins with the other's digits.
    for port in (40005, 4000, 4000):
        assert mapper.add(port)["status"] == 200
    assert mapping.dialed(online, 40005) == "accepted"
    # The firewall runs the package's script after each reload.
    assert router.run(f"{INCLUDE}.type").strip() == "script"
    router.run("fw4 reload")
    mapping.wait_carried(online, 40005)


@spec(CAPABILITY, "Mappings outlast firewall reloads and redials", "After a redial")
def test_a_mapping_outlasts_a_redial(mapper: Mapper) -> None:
    online = mapper.online
    assert mapper.add(40006)["status"] == 200
    before = online.wan_address
    online.redial()
    assert online.wan_address != before
    # At the WAN's new address, which the gateway now reports.
    mapping.wait_carried(online, 40006)
    address = mapping.ask(mapper.host, "igd-address")
    assert address["NewExternalIPAddress"] == online.wan_address


@spec(CAPABILITY, "The mapping daemon restarted when it ends", "The daemon killed")
def test_a_killed_daemon_is_back_with_its_mappings(mapper: Mapper) -> None:
    online, router = mapper.online, mapper.online.router
    assert mapper.add(40007)["status"] == 200
    old = mapping.daemon(router)
    assert old is not None
    router.run(f"kill -9 {old}")
    until(
        lambda: mapping.daemon(router) not in {None, old},
        timeout=mapping.STARTED_TIMEOUT,
        what="another mapping daemon",
    )
    mapping.wait_carried(online, 40007)


def _listed(router: Router) -> dict[tuple[str, int], dict[str, object]]:
    """Return mappings listed by the page backend, by protocol/port."""
    rules = page_answer(router, LUCI_UPNP, "get_status")["rules"]
    return {(rule["proto"], rule["extport"]): rule for rule in rules}


@spec(CAPABILITY, "Port mapping in the web interface", "The page and its mappings")
def test_the_page_s_backend_lists_a_mapping(mapper: Mapper) -> None:
    router = mapper.online.router
    escaped = escape(XSS_DESCRIPTION)
    assert mapper.add(40008, description=XSS_DESCRIPTION)["status"] == 200
    assert "admin/services/upnp" in json.loads(router.run(f"cat {MENU}"))
    assert router.returncode(f"[ -s {VIEW} ]") == 0
    assert router.returncode(f"[ -s {CATALOGUE} ]") == 0
    assert router.ubus(NULL_SESSION, LUCI_UPNP, "get_status")[0] != 0
    assert (
        router.ubus(NULL_SESSION, LUCI_UPNP, "delete_rule", {"token": "TCP:40008"})[0]
        != 0
    )
    # The backend reads the rule the daemon wrote, its counter with it.
    listed = _listed(router)
    assert ("TCP", 40008) in listed, listed
    rule = listed[("TCP", 40008)]
    assert (rule["proto"], rule["intaddr"], rule["intport"]) == (
        "TCP",
        mapper.own,
        PORT,
    )
    assert rule["token"] == "TCP:40008"
    assert "num" not in rule
    assert rule["descr"] == escaped
    with (
        longer_server_calls(router, DRAW_TIMEOUT),
        session(router.address) as browser,
        browser.window(DESKTOP) as page,
    ):
        for path in ("admin/services/upnp", "admin/status/overview"):
            browser.draw(page, path)
            row = page.locator("#upnp_status_table .tr").filter(
                has=page.get_by_text("40008", exact=True)
            )
            row.wait_for()
            assert {
                "TCP",
                "40008",
                mapper.own,
                str(PORT),
                escaped,
            } <= {cell.strip() for cell in row.locator(".td").all_inner_texts()}
            assert page.locator("img[onerror]").count() == 0


@spec(CAPABILITY, "Port mapping in the web interface", "A mapping deleted")
def test_the_page_s_backend_deletes_the_mapping_named(mapper: Mapper) -> None:
    online, router = mapper.online, mapper.online.router
    # Prefix port 4000, TCP and UDP on 40009, 40010, then TCP 40009
    # renewed so its firewall rule keeps its place while its lease moves
    # to the end of the lease file.
    for protocol, port in (
        ("tcp", 4000),
        ("tcp", 40009),
        ("udp", 40009),
        ("tcp", 40010),
        ("tcp", 40009),
    ):
        assert mapper.add(port, protocol=protocol)["status"] == 200
    lease_file = router.run(LEASE_FILE).strip()
    leases_before = router.run(f"cat {lease_file}")
    for bad in ("1", "TCP:40009;1d", ""):
        assert page_answer(router, LUCI_UPNP, "delete_rule", {"token": bad}) == {
            "result": "Bad request"
        }
    assert router.run(f"cat {lease_file}") == leases_before
    token = _listed(router)[("TCP", 40009)]["token"]
    assert token == "TCP:40009"
    assert page_answer(router, LUCI_UPNP, "delete_rule", {"token": token}) == {
        "result": "OK"
    }
    until(
        lambda: mapping.dialed(online, 40009) != "accepted",
        timeout=mapping.STARTED_TIMEOUT,
        what="deleted TCP:40009 closed",
    )
    mapping.wait_carried(online, 4000)
    mapping.wait_carried(online, 40010)
    seen_udp = mapping.reached(online, 40009, protocol="udp")
    assert ipaddress.ip_address(str(seen_udp["address"])) in INTERNET
    remaining = _listed(router)
    assert ("TCP", 40009) not in remaining
    assert {("TCP", 4000), ("UDP", 40009), ("TCP", 40010)} <= remaining.keys()
