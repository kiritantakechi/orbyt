"""network/dns: dnsmasq serves the LAN via the proxy or the WAN's DNS.

dnsmasq asks the proxy's backend first, and the WAN's resolvers when it
is off.

Names under any.example.net all resolve on the emulated internet, so
every test asks a name no cache has seen. The emulated internet lives in
the documentation ranges, which dnsmasq's rebind protection counts as
private: the module lets its zone through, as an operator does for a
local domain.

Whether the backend resolved a name: honk names no query in its log, so
it is what honk's DNS cache holds, which the module reads through honk's
native API; sing-box logs each answer it gets, with its name.

The LAN's names are under ``internal`` (internal-domain), the
emulated hosts' by the names they give with their leases.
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
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.image import DEFAULT_DOMAIN, DEFAULT_HOSTNAME
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.net import DIRECT_TARGET, ROUTER_ADDRESS
from orbyt_tests.services import app
from orbyt_tests.services.datapath import (
    BACKEND,
    HONK,
    HONK_LAN_L2,
    NATIVE_API,
    PROXY_MODEL,
    PROXY_TIMEOUT,
    hooks,
    native_api,
    proxy_pid,
    proxy_start,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.services.datapath import Online

CAPABILITY = "network/dns"
PROXY_DNS_PORT = 5353
DNS_MODEL = PROXY_MODEL + NATIVE_API
# What a DNS server answers for a name that does not exist (RFC 1035).
NAME_ERROR = 3
# dnsmasq's configuration as its package ships it, as an earlier
# release's first boot left it, and the image's defaults that name the
# LAN's domain, as the first boot finds them (internal-domain D1).
DHCP_CONFIG = "/etc/config/dhcp"
PACKAGED_DHCP = f"/rom{DHCP_CONFIG}"
NAME_DEFAULTS = "/rom/etc/uci-defaults/89-orbyt-name"
# The LAN's domain and the one dnsmasq answers alone.
DOMAINS = "uci get dhcp.@dnsmasq[0].domain && uci get dhcp.@dnsmasq[0].local"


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
    status, body = native_api(online.client(), online.router.address, path)
    assert status == HTTPStatus.OK, (status, body)
    return int(json.loads(body)["total"]) > 0


def _resolve(online: Online, name: str, **options: str) -> dict[str, object]:
    arguments = [f"--{key}={value}" for key, value in options.items()]
    return online.client().probe(
        "resolve", name, "--server", online.router.address, *arguments
    )


pytestmark = pytest.mark.usefixtures("internet_zone")


@pytest.fixture(scope="module", autouse=True)
def proxy_with_api(proxy: Online) -> None:
    """Run the backend with its API: honk's tells its DNS cache."""
    proxy_start(proxy.router, DNS_MODEL)


@pytest.fixture
def proxy_restored(proxy: Online) -> Iterator[Online]:
    """Start the backend again after a test that stops it."""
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
    "The LAN's names under internal",
    "Query a name under internal that no host holds",
)
def test_unknown_local_names_stay_local(proxy: Online) -> None:
    # dnsmasq answers the domain alone: the proxy never sees the name,
    # nor the WAN's resolvers behind it.
    name = _fresh(DEFAULT_DOMAIN)
    assert _resolve(proxy, name) == {"rcode": NAME_ERROR, "answers": []}
    assert not _is_resolved(proxy, name)


@spec(CAPABILITY, "The LAN's names under internal", "An upgrade from the domain lan")
def test_an_upgrade_moves_the_lan_s_domain(proxy: Online) -> None:
    router = proxy.router
    saved = scratch("dhcp-saved")
    router.run(f"cp -p {DHCP_CONFIG} {saved}")
    try:
        # A release before the change: the package's file, its domain
        # unchanged, and the defaults run over it.
        router.run(f"cp -p {PACKAGED_DHCP} {DHCP_CONFIG}")
        assert router.run(DOMAINS).split() == ["lan", "/lan/"]
        router.run(f"sh {NAME_DEFAULTS}")
        assert router.run(DOMAINS).split() == ["internal", "/internal/"]
        # A domain the operator chose is theirs.
        router.run(
            f"cp -p {PACKAGED_DHCP} {DHCP_CONFIG}"
            " && uci set dhcp.@dnsmasq[0].domain=home.arpa"
            " && uci set dhcp.@dnsmasq[0].local=/home.arpa/"
            f" && uci commit dhcp && sh {NAME_DEFAULTS}"
        )
        assert router.run(DOMAINS).split() == ["home.arpa", "/home.arpa/"]
    finally:
        router.run(f"cp -p {saved} {DHCP_CONFIG}")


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
    router = proxy_restored.router
    router.run(f"{BACKEND.service} stop")
    until(
        lambda: not proxy_pid(router),
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name} gone",
    )
    assert _resolve(proxy_restored, _fresh()) == {
        "rcode": 0,
        "answers": [DIRECT_TARGET[0]],
    }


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
