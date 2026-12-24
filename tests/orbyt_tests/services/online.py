"""The router online behind the emulated ISP.

``Online`` is the router with its dial-up credentials pushed: its PPP
session at the ISP, its WAN address, the LAN clients with their
addresses, a redial, and the datapath's state for a failed test's
report.
"""

import ipaddress
import json
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Self, cast

from orbyt_tests.device.arguments import command_lines
from orbyt_tests.device.shell import REACHABLE_TIMEOUT
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.internet import CLOUDFLARE_EDGE, SERVERS
from orbyt_tests.sandbox.isp import DELEGATED_PREFIX, LOGIN, WAN_PREFIX
from orbyt_tests.sandbox.topology import DIRECT_NAME, DIRECT_TARGET, WAN_DEVICE
from orbyt_tests.services.hooks import EINAT, QOSIFY, hooks, wan_holds
from orbyt_tests.services.nat import EINAT_RULE
from orbyt_tests.services.proxy import BACKEND, proxy_pid

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.isp import ISP, Session
    from orbyt_tests.sandbox.net import Netns, Network

ONLINE_TIMEOUT = 180
LAN_CLIENTS = ("client-a", "client-b")
# What a failure's report shows of the datapath (failure-diagnostics
# D3): each LAN client's addresses and routes, the router's WAN and its
# log with the firewall's reloads, dnsmasq's log and processes, which
# serve the clients' leases, the kernel's storage messages (a full or
# failing overlay shows there), the backend's log (Backend.log), the
# ISP's log.
CLIENT_STATE = (
    ("ip", "addr", "show", "dev", "eth0"),
    ("ip", "-4", "route"),
    ("ip", "-6", "route"),
)
ROUTER_STATE = (
    "ifstatus wan",
    "ifstatus wan6",
    "logread | grep -e pppd -e odhcp6c -e odhcpd -e netifd -e firewall | tail -n 60",
    "logread -e dnsmasq | tail -n 20; ps w | grep dnsmasq",
    "dmesg | grep -iE 'f2fs|mmc|I/O error|no space' | tail -n 20",
)
ISP_LOG_LINES = 40
# What a wait for the datapath on pppoe-wan reports when it times out:
# which device qosify took for each of its interfaces and whether it set
# it up, the device as it is now, what tc holds on it, and the end of
# the log. tailscaled logs every route change, and the emulated ISP
# advertises its prefixes every few seconds.
WAN_STATE = (
    f"{{ ubus call qosify status; ip -o link show dev {WAN_DEVICE};"
    f" tc qdisc show dev {WAN_DEVICE};"
    f" tc filter show dev {WAN_DEVICE} ingress;"
    f" tc filter show dev {WAN_DEVICE} egress;"
    " logread | grep -v tailscaled | tail -n 40; } 2>&1"
)
# How long a LAN client that is not set up is left before it asks for
# its lease again: every request starts its DHCP client over, and a
# router that is slow to answer would never see one through if asked
# more often.
RENEW_INTERVAL = 30.0
# How long wan6 stays up, settled, before the datapath counts as up.
# After a dial, wan6 went down and up once more 1 to 4 s after it first
# came up, settled already: odhcp6c started its DHCPv6 exchange over.
# The router then has no IPv6 route out, and the firewall reloads after
# it (runs 46993273102, 47042870890, 47518900393).
WAN6_STEADY = 10
# netifd runs the hotplug handlers of interface events one event at a
# time, under this command line. After a dial the firewall reloads for
# wan and for every change of wan6, and each reload restarts miniupnpd,
# whose chains stay empty until it has read its leases back.
IFACE_HOTPLUG = "/sbin/hotplug-call iface"
# Polls in a row that find none of them: netifd starts the next event's
# handlers as soon as the last ones end.
QUIET_POLLS = 3


def wan_datapath(router: Router) -> tuple[Mapping[str, list[str]], ...]:
    """Return what pppoe-wan should hold now.

    That is einat's and qosify's programs, and the backend's while it
    runs.
    """
    if proxy_pid(router):
        return (EINAT, QOSIFY, BACKEND.wan)
    return (EINAT, QOSIFY)


def interface(router: Router, name: str) -> JSONObject:
    """Return netifd's status of a logical interface."""
    return cast("JSONObject", json.loads(router.run(f"ifstatus {name}")))


def is_wan6_settled(status: JSONObject) -> bool:
    """Return whether wan6 holds the delegated prefix and a WAN address.

    The address is odhcp6c's, in the prefix the ISP advertises.
    """
    advertised = ipaddress.IPv6Network(WAN_PREFIX)
    return bool(status.get("ipv6-prefix")) and any(
        ipaddress.IPv6Address(entry["address"]) in advertised
        for entry in status.get("ipv6-address", ())
    )


def is_wan6_steady(status: JSONObject) -> bool:
    """Return whether wan6 has settled and been up WAN6_STEADY s.

    Settled is not enough: wan6 can go down and up once more after it
    settled, and its uptime starts again with that.
    """
    return is_wan6_settled(status) and int(status.get("uptime", 0)) >= WAN6_STEADY


def is_iface_hotplug_running(lines: str) -> bool:
    """Return whether an interface event's hotplug handlers run.

    ``lines`` is every process's command line, one a line.
    """
    return any(IFACE_HOTPLUG in line for line in lines.splitlines())


def _usable_addresses(shown: str) -> tuple[str, str] | None:
    """Return the IPv4 and global IPv6 address ``ip -o addr`` shows.

    The result is None until both are usable.

    An IPv6 address is usable once duplicate address detection is done
    with it (no longer tentative); before, no connection can take it as
    its source.
    """
    lines = shown.splitlines()
    addresses = [
        line.split()[3].split("/")[0] for line in lines if " tentative " not in line
    ]
    ipv4 = [a for a in addresses if ":" not in a]
    ipv6 = [
        a
        for a in addresses
        if ":" in a and ipaddress.IPv6Address(a) in DELEGATED_PREFIX
    ]
    return (ipv4[0], ipv6[0]) if ipv4 and ipv6 else None


def lan_addresses(client: Netns) -> tuple[str, str] | None:
    """Return a LAN client's IPv4 and global IPv6 address.

    The result is None until it can use both.
    """
    return _usable_addresses(client.run("ip", "-o", "addr", "show", "dev", "eth0"))


def dhcp_leases(router: Router) -> dict[str, int]:
    """Return the router's DHCP leases.

    Each client's hostname maps to when its lease ends.
    """
    leases = {}
    for line in router.run("cat /tmp/dhcp.leases").splitlines():
        match line.split():
            case [expiry, _, _, hostname, *_]:
                leases[hostname] = int(expiry)
            case _:
                pass
    return leases


def _session(router: Router, isp: ISP, other_than: Session | None) -> Session | None:
    # ifup reloads netifd first, which can leave a slow router's netifd
    # without an answer for a while (CI's run 38138320189): no answer is
    # no session yet.
    shown = router.try_run("ifstatus wan")
    if shown is None:
        return None
    status = cast("JSONObject", json.loads(shown))
    addresses = status.get("ipv4-address") or []
    if not status.get("up") or not addresses:
        return None
    peer = str(addresses[0]["address"])
    if other_than is not None and peer == other_than.peer:
        return None
    return isp.session(peer)


def _wait_session(router: Router, isp: ISP, other_than: Session | None) -> Session:
    return until(
        lambda: _session(router, isp, other_than),
        timeout=ONLINE_TIMEOUT,
        what="PPP session",
    )


def _dial_in(router: Router, network: Network) -> tuple[dict[str, int], float]:
    """Push the ISP's account to the router and bring its WAN up.

    Return the leases the router held then, and when the LAN clients
    asked for theirs again.

    The LAN clients announce themselves again, as they would to a router
    that has come back: a lease renewal (with their hostname) and a
    router solicitation. A router back at its snapshot still holds their
    leases from the boot, which count once renewed; a reset one holds
    none.
    """
    user, password = map(shlex.quote, LOGIN)
    router.run(
        f"uci set network.wan.username={user}"
        f" && uci set network.wan.password={password}"
        " && uci commit network && ifup wan"
    )
    stale = dhcp_leases(router)
    asked = time.monotonic()
    for name in LAN_CLIENTS:
        network.renew(name)
    return stale, asked


def _part(title: str, read: Callable[[], str | None]) -> str:
    """Return ``title`` and what ``read`` returns.

    If it returned nothing, say why.
    """
    try:
        shown = read()
    # A report of a failure must not fail itself: any error is shown
    # instead.
    except Exception as error:  # noqa: BLE001
        shown = f"({type(error).__name__}: {error})"
    return f"--- {title}\n{'(no answer)' if shown is None else shown}"


@dataclass(slots=True)
class Online:
    """The router dialed in at the ISP, its LAN clients configured."""

    router: Router
    isp: ISP
    network: Network
    session: Session
    recovery: float = 0.0
    # The leases the LAN clients held when the router came back, which
    # they renew, and when each client last asked for its lease.
    stale_leases: dict[str, int] = field(default_factory=dict, repr=False)
    asked: dict[str, float] = field(default_factory=dict, repr=False)

    @classmethod
    def dial(cls, router: Router, isp: ISP, network: Network) -> Self:
        """Push the credentials and wait until the router is online.

        The router has just jumped back to its snapshot (_dial_in).
        """
        stale, asked = _dial_in(router, network)
        online = cls(
            router,
            isp,
            network,
            _wait_session(router, isp, None),
            stale_leases=stale,
            asked=dict.fromkeys(LAN_CLIENTS, asked),
        )
        online.wait_datapath()
        return online

    def dial_again(self) -> Session:
        """Push the credentials again; wait until the router is online.

        The router forgot them with a factory reset (_dial_in). Return
        the old session, which ended with it.
        """
        self.stale_leases, asked = _dial_in(self.router, self.network)
        self.asked = dict.fromkeys(LAN_CLIENTS, asked)
        return self.reconnected()

    def let_internet_through(self) -> None:
        """Let the emulated internet past dnsmasq's rebind protection.

        Its addresses are documentation ranges, which the protection
        counts as private; an operator lets a local domain through the
        same way. The domains are those of its servers' names
        (internet.SERVERS) and of Cloudflare's edge.

        dnsmasq restarts to take it after the reload has returned, the
        old instance listening meanwhile, so this waits for the router
        to answer a LAN query with an address the protection held back
        (DNS to a private address passes the proxy natively).
        """
        named = (*SERVERS, *CLOUDFLARE_EDGE)
        domains = sorted({name.split(".", 1)[1] for name, _ in named})
        self.router.run(
            " && ".join(
                f"uci add_list dhcp.@dnsmasq[0].rebind_domain={domain}"
                for domain in domains
            )
            + " && uci commit dhcp && /etc/init.d/dnsmasq reload"
        )
        until(
            lambda: self.resolved(DIRECT_NAME) == [DIRECT_TARGET[0]],
            timeout=ONLINE_TIMEOUT,
            what=f"{DIRECT_NAME} resolved by dnsmasq with the exception",
        )

    def resolved(self, name: str) -> list[str]:
        """Return the router's answers to a LAN client asking ``name``.

        There are none while the router restarts.
        """
        try:
            seen = self.client().probe("resolve", name, "--server", self.router.address)
        except subprocess.CalledProcessError:
            return []
        return cast("list[str]", seen["answers"])

    @property
    def wan_address(self) -> str:
        """The address the ISP gave the router."""
        return self.session.peer

    def client(self, name: str = "client-a") -> Netns:
        """Return a LAN client's namespace."""
        return self.network[name]

    def addresses(self, name: str = "client-a") -> tuple[str, str]:
        """Return a LAN client's IPv4 and global IPv6 addresses."""
        found = lan_addresses(self.client(name))
        if found is None:
            msg = f"{name} has no addresses"
            raise LookupError(msg)
        return found

    def router_addresses(self) -> tuple[str, str]:
        """Return the router's LAN IPv4 and global IPv6 addresses."""
        found = _usable_addresses(self.router.run("ip -o addr show dev br-lan"))
        if found is None:
            msg = "the router has no usable LAN addresses"
            raise LookupError(msg)
        return found

    def reboot(self, *, while_off: Callable[[], object] | None = None) -> None:
        """Reboot the router and wait until it is online again.

        The wait includes the LAN clients.

        ``while_off`` changes hardware while the router is off
        (Router.reboot).
        """
        self.router.reboot(while_off=while_off)
        self.reconnected()

    def redial(self) -> Session:
        """End the session from the ISP side; wait until online again.

        Return the old session.
        """
        self.isp.hang_up(self.session)
        return self.reconnected()

    def reconnected(self) -> Session:
        """Wait for a new session and the datapath; return the old one.

        The old session has ended.

        ``recovery`` is then how long einat, qosify and the running
        backend took to attach to the new pppoe-wan (wan_datapath),
        counted from the session coming up.
        """
        previous = self.session
        self.session = _wait_session(self.router, self.isp, previous)
        self.wait_datapath()
        return previous

    def wait_datapath(self) -> None:
        """Wait until the datapath and the LAN clients are up.

        That is einat and qosify on pppoe-wan, and the backend's WAN
        programs while it runs, the delegated prefix and wan6's address
        from the ISP's advertisement, held WAN6_STEADY s, the handlers
        of the interface events done, and the LAN clients.
        """
        start = time.monotonic()
        until(
            lambda: wan_holds(
                hooks(self.router, WAN_DEVICE), *wan_datapath(self.router)
            ),
            timeout=ONLINE_TIMEOUT,
            what="einat, qosify and the running backend on pppoe-wan",
            notes=lambda: [
                f"{WAN_DEVICE} holds {hooks(self.router, WAN_DEVICE)}",
                self.router.run(WAN_STATE),
            ],
        )
        self.recovery = time.monotonic() - start
        until(
            lambda: (
                set(EINAT_RULE.findall(self.router.run("nft list ruleset")))
                == {"nat", "rule"}
            ),
            timeout=ONLINE_TIMEOUT,
            what="einat's firewall rules",
        )
        until(
            lambda: is_wan6_steady(interface(self.router, "wan6")),
            timeout=ONLINE_TIMEOUT,
            what=f"delegated prefix and the ISP's advertisement for {WAN6_STEADY} s",
            notes=lambda: [self.router.run("ifstatus wan6")],
        )
        self._wait_hotplug()
        for name in LAN_CLIENTS:
            until(
                lambda n=name: self._is_lan_ready(n),
                timeout=ONLINE_TIMEOUT,
                what=f"{name} addresses and routes",
                every=3,
            )

    def _wait_hotplug(self) -> None:
        """Wait until no interface event's hotplug handlers run.

        That is QUIET_POLLS polls in a row, a second apart.
        """
        quiet = 0

        def is_done() -> bool:
            nonlocal quiet
            running = is_iface_hotplug_running(command_lines(self.router))
            quiet = 0 if running else quiet + 1
            return quiet >= QUIET_POLLS

        until(
            is_done,
            timeout=ONLINE_TIMEOUT,
            what="the interface events' hotplug handlers done",
            notes=lambda: [
                line
                for line in command_lines(self.router).splitlines()
                if IFACE_HOTPLUG in line
            ],
        )

    def _is_lan_ready(self, name: str) -> bool:
        """Return whether a LAN client is ready.

        A client is ready once it is set up and the router knows it.

        That is: its addresses, an IPv6 default route, and a lease at
        the router, with its hostname, newer than the one it had to
        renew. A client that is not there yet asks again, as a host does
        when it (re)attaches: a router solicitation, and a lease renewal
        once its last request had time.
        """
        client = self.client(name)
        lease = dhcp_leases(self.router).get(name)
        if (
            lan_addresses(client)
            and client.run("ip", "-6", "route", "show", "default")
            and lease is not None
            and lease > self.stale_leases.get(name, 0)
        ):
            return True
        client.probe("solicit-router", "eth0")
        if time.monotonic() - self.asked.get(name, 0.0) > RENEW_INTERVAL:
            self.network.renew(name)
            self.asked[name] = time.monotonic()
        return False

    def state(self) -> str:
        """Return the datapath's state as text (failure-diagnostics D3).

        It goes into a failure's report.

        Each part is read on its own, and one that cannot be read says
        why. The router is asked first whether it answers at all, so
        that a router that does not costs seconds, not a connection's
        wait for each of its parts (test-fidelity D10).
        """
        parts = [
            _part(
                f"{name}$ {' '.join(command)}", partial(self.client(name).run, *command)
            )
            for name in LAN_CLIENTS
            for command in CLIENT_STATE
        ]
        if self.router.is_reachable():
            parts += [
                _part(f"router$ {command}", partial(self.router.try_run, command))
                for command in (*ROUTER_STATE, BACKEND.log)
            ]
        else:
            parts.append(
                f"--- router\n(no new connection within {REACHABLE_TIMEOUT} s)"
            )
        parts += [
            _part("ISP sessions", lambda: "\n".join(map(str, self.isp.sessions()))),
            _part("ISP pppd log", partial(self.isp.log, ISP_LOG_LINES)),
        ]
        return "\n".join(parts)
