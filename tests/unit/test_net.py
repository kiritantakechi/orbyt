"""Unit tests of orbyt_tests.sandbox.net.

They cover the sandbox topology, built without the emulator.

The addresses and routes are those of r4s-ebpf-datapath D11,
written out here rather than read back from ``TOPOLOGY``.
"""

from http import HTTPStatus
from typing import TYPE_CHECKING, cast

import pytest

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import acme
from orbyt_tests.sandbox.internet import REGISTRY
from orbyt_tests.sandbox.isp import RESOLVER
from orbyt_tests.sandbox.net import ip

if TYPE_CHECKING:
    from orbyt_tests.sandbox.net import Netns, Network

# namespace -> (addresses on eth1 for isp / eth0 otherwise, default
# gateways)
INTERNET = frozendict(
    {
        "isp": (
            (
                "203.0.113.1/24",
                "198.51.100.1/24",
                "2001:db8:ffff::1/64",
                "2001:db8:53::1/64",
            ),
            (),
        ),
        "inet": (
            (
                "203.0.113.53/24",
                "203.0.113.10/24",
                "203.0.113.20/24",
                "2001:db8:ffff::53/64",
            ),
            ("203.0.113.1", "2001:db8:ffff::1"),
        ),
        "proxy": (
            ("198.51.100.53/24", "2001:db8:53::53/64"),
            ("198.51.100.1", "2001:db8:53::1"),
        ),
        "landing": (("198.51.100.54/24",), ("198.51.100.1",)),
        "wg-peer": (
            ("203.0.113.60/24", "2001:db8:ffff::60/64"),
            ("203.0.113.1", "2001:db8:ffff::1"),
        ),
        "ts-peer": (
            ("203.0.113.70/24", "2001:db8:ffff::70/64"),
            ("203.0.113.1", "2001:db8:ffff::1"),
        ),
    }
)
# How long a link going away may take to leave sysfs.
SYSFS_TIMEOUT = 10


@pytest.mark.parametrize("name", INTERNET)
def test_internet_hosts_have_their_addresses_and_routes(
    network: Network, name: str
) -> None:
    addresses, gateways = INTERNET[name]
    device = "eth1" if name == "isp" else "eth0"
    shown = network[name].run("ip", "-o", "addr", "show", "dev", device).split()
    assert set(addresses) <= set(shown)
    for gateway, family in zip(gateways, ("-4", "-6"), strict=False):
        route = network[name].run("ip", family, "route", "show", "default").split()
        assert route[:3] == ["default", "via", gateway]


def _link_views(netns: Netns) -> tuple[set[str], set[str]]:
    """Return the links ip shows in ``netns`` and those of its sysfs."""
    shown = netns.run("ip", "-o", "link", "show")
    links = {line.split(": ")[1].split("@")[0] for line in shown.splitlines()}
    return links, set(netns.run("ls", "/sys/class/net").split())


def _views_agree(netns: Netns) -> bool:
    """Return whether ip and sysfs show ``netns`` the same links."""
    shown, held = _link_views(netns)
    return shown == held


@pytest.mark.parametrize("name", INTERNET)
def test_internet_hosts_see_their_own_links_in_sysfs(
    network: Network, name: str
) -> None:
    # tailscaled on ts-peer opens its TUN's queues under /sys/class/net.
    # A link going away, such as the PPP link of a session the ISP ends,
    # leaves ip's list before sysfs: the two agree once it is gone.
    netns = network[name]
    until(
        lambda: _views_agree(netns),
        timeout=SYSFS_TIMEOUT,
        every=0.2,
        what=f"{name}'s own links in its sysfs",
        notes=lambda: [f"ip, sysfs: {_link_views(netns)}"],
    )


def test_isp_forwards_between_internet_hosts(network: Network) -> None:
    for target in ("203.0.113.10", "2001:db8:ffff::10"):
        network["proxy"].run("ping", "-c", "1", "-W", "2", target)


def test_internet_resolver_serves_example_test(network: Network) -> None:
    for kind, answer in (("A", "203.0.113.20"), ("AAAA", "2001:db8:ffff::20")):
        seen = network["proxy"].probe(
            "resolve", "proxied.example.net", "--server", RESOLVER[0], "--type", kind
        )
        assert seen == {"rcode": 0, "answers": [answer]}


@pytest.mark.parametrize(
    ("bridge", "ports"),
    [
        ("br-lan", {"emu-lan", "v0-client-a", "v0-client-b"}),
        ("br-wan", {"emu-wan", "v0-isp"}),
        ("br-inet", {"v1-isp", "v0-inet", "v0-proxy", "v0-landing"}),
    ],
)
def test_bridges_join_their_ports(
    network: Network, bridge: str, ports: set[str]
) -> None:
    del network  # requested for the bridges
    shown = ip("-o", "link", "show", "master", bridge)
    assert {line.split(": ")[1].split("@")[0] for line in shown.splitlines()} >= ports


@pytest.mark.parametrize(
    ("server", "path"),
    [("registry.example.net", "/v2/"), ("headscale.example.net", "/health")],
)
def test_servers_answer_over_tls_of_the_test_ca(
    network: Network, server: str, path: str
) -> None:
    # r4s-services D10: the registry and headscale on inet, named by the
    # sandbox's hosts file and by the internet's resolver.
    ca = network.layout.pki.ca
    network["proxy"].run(
        "curl", "-sfo", "/dev/null", "--cacert", str(ca), f"https://{server}{path}"
    )
    answer = network["proxy"].probe("resolve", server, "--server", RESOLVER[0])
    assert answer["answers"]


def test_the_tls_probe_verifies_against_a_root_and_a_name(network: Network) -> None:
    # The registry's certificate is the sandbox CA's: verified against
    # that root for its name, not for another name, and not against the
    # root the ACME authority issues under.
    name, address = REGISTRY
    client, ca = network["proxy"], str(network.layout.pki.ca)
    seen = client.probe("tls", address, "--name", name, "--root", ca, "--path", "/v2/")
    assert seen["verified"] is True
    assert seen["status"] == HTTPStatus.OK
    assert name in cast("list[str]", seen["names"])
    assert seen["serial"]
    other = client.probe("tls", address, "--name", "other.example.net", "--root", ca)
    assert other["verified"] is False
    foreign = str(acme.root(network))
    unknown = client.probe("tls", address, "--name", name, "--root", foreign)
    assert unknown["verified"] is False
