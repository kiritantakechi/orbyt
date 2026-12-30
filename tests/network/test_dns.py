"""network/dns: dnsmasq serves the LAN via the proxy or the WAN's DNS.

dnsmasq asks the proxy's backend first, and the WAN's resolvers when it
is off or cannot answer.

Names under any.example.net all resolve on the emulated internet, so
every test asks a name no cache has seen. The emulated internet lives in
the documentation ranges, which dnsmasq's rebind protection counts as
private: the module lets its zone through, as an operator does for a
local domain.

Whether the backend resolved a name: honk names no query in its log, so
it is what honk's DNS cache holds, which the module reads through honk's
native API; sing-box logs each answer it gets, with its name.

The LAN's names live under ``internal``, with emulated hosts registered
under the names supplied in their DHCP leases.
"""

import json
import shlex
import subprocess
import uuid
from http import HTTPStatus
from typing import TYPE_CHECKING
from urllib.parse import quote

import pytest

from orbyt_tests import spec
from orbyt_tests.model.image import DEFAULT_DOMAIN, DEFAULT_HOSTNAME
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.isp import RESOLVER
from orbyt_tests.sandbox.topology import DIRECT_TARGET, DNS_PORT, ROUTER_ADDRESS
from orbyt_tests.services import app
from orbyt_tests.services.honk import HONK, HONK_LAN_L2
from orbyt_tests.services.hooks import hooks
from orbyt_tests.services.proxy import (
    BACKEND,
    EACH_BACKEND,
    PROXY_MODEL,
    proxy_start,
)
from orbyt_tests.services.proxy_api import PROXY_API, proxy_api

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.services.online import Online

CAPABILITY = "network/dns"
PROXY_DNS_PORT = 5353
DNS_MODEL = PROXY_MODEL + PROXY_API
# The model with a DNS server that nothing listens on: the resolver's
# address, at the port next to DNS's.
REFUSING_MODEL = PROXY_MODEL.replace(
    f"udp://{RESOLVER[0]}:{DNS_PORT}", f"udp://{RESOLVER[0]}:{DNS_PORT + 1}"
)
# A domain the model's DNS rules reject, whose names the WAN's resolver
# knows, and the model with that rule.
REJECTED_DOMAIN = "rejected.any.example.net"
REJECTING_MODEL = f"""{DNS_MODEL}
[[dns.rule]]
domain_suffix = ["{REJECTED_DOMAIN}"]
to = "reject"
"""
# A bridge that gives the router a route as it comes up, as a container
# network's does.
BRIDGE = "dns-route"
BRIDGE_ADDRESS = "10.99.0.1/24"
# Whether a query waits at one of dnsmasq's sockets, and the seconds in
# which it gets there: a stopped dnsmasq goes on after them in any case.
QUERY_WAITS = (
    f"ss -Hlun 'sport = :{DNS_PORT}' | awk '$2 {{ found = 1 }} END {{ exit !found }}'"
)
QUERY_TIMEOUT = 10
# What a DNS server answers for a name that does not exist (RFC 1035).
NAME_ERROR = 3


def _fresh(domain: str = "any.example.net") -> str:
    return f"{uuid.uuid4().hex[:12]}.{domain}"


def _is_resolved(online: Online, name: str) -> bool:
    """Return whether the proxy's backend resolved ``name``.

    honk's DNS cache holds it then, and sing-box's log names it.
    """
    if BACKEND is not HONK:
        logged = f"logread -e {BACKEND.name} | grep -qF -- {shlex.quote(f' {name}.')}"
        return online.router.returncode(logged) == 0
    path = f"/api/v1/dns/cache?name={quote(name)}"
    status, body = proxy_api(online.client(), online.router.address, path)
    assert status == HTTPStatus.OK, (status, body)
    return int(json.loads(body)["total"]) > 0


def _resolve(online: Online, name: str, **options: str) -> dict[str, object]:
    arguments = [f"--{key}={value}" for key, value in options.items()]
    return online.client().probe(
        "resolve", name, "--server", online.router.address, *arguments
    )


pytestmark = EACH_BACKEND


@pytest.fixture(scope="module", autouse=True)
def proxy_with_api(proxy: Online, internet_zone: Online) -> None:
    """Run the backend with its API: honk's tells its DNS cache."""
    del internet_zone  # let sandbox domains past dnsmasq's rebind protection
    proxy_start(proxy.router, DNS_MODEL)


@pytest.fixture
def proxy_restored(proxy: Online) -> Iterator[Online]:
    """Start the backend again after a test that stops or changes it."""
    yield proxy
    proxy_start(proxy.router, DNS_MODEL)


@spec(CAPABILITY, "dnsmasq remains the LAN DNS server", "Query a local hostname")
def test_local_names_stay_local(proxy: Online) -> None:
    ipv4_b, _ = proxy.addresses("client-b")
    name = f"client-b.{DEFAULT_DOMAIN}"
    assert _resolve(proxy, name) == {"rcode": 0, "answers": [ipv4_b]}
    assert not _is_resolved(proxy, name)


@spec(
    CAPABILITY,
    "The LAN's own domain",
    "Query a name under internal that no host holds",
)
def test_unknown_local_names_stay_local(proxy: Online) -> None:
    # dnsmasq answers the domain alone: the proxy never sees the name,
    # nor the WAN's resolvers behind it.
    name = _fresh(DEFAULT_DOMAIN)
    assert _resolve(proxy, name) == {"rcode": NAME_ERROR, "answers": []}
    assert not _is_resolved(proxy, name)


@spec(CAPABILITY, "External domains resolved by the proxy", "Query an external domain")
def test_external_names_go_through_the_proxy(proxy: Online) -> None:
    name = _fresh()
    assert _resolve(proxy, name) == {"rcode": 0, "answers": [DIRECT_TARGET[0]]}
    assert _is_resolved(proxy, name)


@spec(
    CAPABILITY,
    "External domains resolved by the proxy",
    "Query an external domain over TCP",
)
def test_external_names_go_through_the_proxy_over_tcp(proxy: Online) -> None:
    # dnsmasq asks its server over TCP what it was asked over TCP: the
    # proxy answers it there too, where a refusal would send dnsmasq on
    # to the WAN's resolvers.
    name = _fresh()
    seen = proxy.client().probe(
        "resolve", name, "--server", proxy.router.address, "--tcp"
    )
    assert seen == {"rcode": 0, "answers": [DIRECT_TARGET[0]]}
    assert _is_resolved(proxy, name)


@spec(CAPABILITY, "A rejected name stays rejected", "Query a rejected domain")
def test_a_rejected_name_gets_an_empty_answer(proxy_restored: Online) -> None:
    proxy_start(proxy_restored.router, REJECTING_MODEL)
    # A failure instead would send dnsmasq on to the WAN's resolver,
    # which knows the name.
    name = _fresh(REJECTED_DOMAIN)
    assert _resolve(proxy_restored, name) == {"rcode": 0, "answers": []}
    assert _resolve(proxy_restored, _fresh())["answers"] == [DIRECT_TARGET[0]]


@spec(
    CAPABILITY,
    "DNS to private addresses reaches its server",
    "Query the router while the proxy runs",
)
def test_the_router_answers_its_own_names(proxy: Online) -> None:
    # The router's own name, which dnsmasq answers itself: the proxy,
    # which would intercept DNS to a public resolver, leaves DNS to the
    # router's address to dnsmasq.
    name = f"{DEFAULT_HOSTNAME}.{DEFAULT_DOMAIN}"
    assert _resolve(proxy, name) == {"rcode": 0, "answers": [ROUTER_ADDRESS]}
    assert not _is_resolved(proxy, name)


@spec(
    CAPABILITY,
    "Fall back to upstream DNS without the proxy",
    "Resolve after the proxy stops",
)
def test_resolving_goes_on_without_the_proxy(proxy_restored: Online) -> None:
    proxy_restored.router.run(f"{BACKEND.service} stop")
    assert _resolve(proxy_restored, _fresh()) == {
        "rcode": 0,
        "answers": [DIRECT_TARGET[0]],
    }


@spec(
    CAPABILITY,
    "Fall back to upstream DNS without the proxy",
    "Resolve while the proxy's servers refuse",
)
def test_resolving_goes_on_without_the_proxy_s_servers(proxy_restored: Online) -> None:
    assert REFUSING_MODEL != PROXY_MODEL
    proxy_start(proxy_restored.router, REFUSING_MODEL)
    assert _resolve(proxy_restored, _fresh()) == {
        "rcode": 0,
        "answers": [DIRECT_TARGET[0]],
    }


@spec(
    CAPABILITY,
    "Fall back to upstream DNS without the proxy",
    "Resolve as an interface comes up",
)
def test_resolving_goes_on_as_an_interface_comes_up(proxy_restored: Online) -> None:
    router = proxy_restored.router
    router.run(f"{BACKEND.service} stop")
    # The oldest: a helper that runs lease scripts has the same name.
    dnsmasq = router.run("pgrep -o -x dnsmasq")
    try:
        router.run(
            f"ip link add {BRIDGE} type bridge"
            f" && ip address add {BRIDGE_ADDRESS} dev {BRIDGE}"
        )
        # Held still, dnsmasq meets the query and the bridge's route in
        # one turn, as it may at any boot.
        router.run(f"kill -STOP {dnsmasq}")
        router.detach(
            f"for _ in $(seq {QUERY_TIMEOUT}); do {QUERY_WAITS} && break; sleep 1; done"
            f"; ip link set {BRIDGE} up; kill -CONT {dnsmasq}"
        )
        for name in (_fresh(), _fresh()):
            assert _resolve(proxy_restored, name) == {
                "rcode": 0,
                "answers": [DIRECT_TARGET[0]],
            }
    finally:
        router.run(f"kill -CONT {dnsmasq}; ip link del {BRIDGE} 2>/dev/null || true")


@spec(CAPABILITY, "Proxy DNS port not exposed", "Query the proxy's DNS port from LAN")
def test_the_proxy_s_dns_port_is_closed_to_the_lan(proxy: Online) -> None:
    # Nothing listens there but on the loopback address: no answer
    # comes, and the probe, whose socket hears no ICMP error, gives up
    # waiting.
    with pytest.raises(subprocess.CalledProcessError, match="TimeoutError"):
        _resolve(proxy, _fresh(), port=str(PROXY_DNS_PORT))
    assert "127.0.0.1:5353" in proxy.router.run(f"ss -Hlun 'sport = :{PROXY_DNS_PORT}'")


@spec(
    CAPABILITY,
    "DNS to private addresses reaches its server",
    "Resolve a container's name",
)
def test_containers_resolve_through_their_network(app_pod: Online) -> None:
    router = app_pod.router
    # The proxy takes the container bridge, and passes its DNS to a
    # private address: honk once it has bound the bridge, sing-box by
    # the bridge's name.
    if BACKEND is HONK:
        until(
            lambda: hooks(router, "podman0") == HONK_LAN_L2,
            timeout=60,
            what="honk on podman0",
        )
    answer = router.run(f"podman exec {app.CONTAINER} nslookup {app.POD} {app.GATEWAY}")
    assert app.ADDRESS in answer, answer
