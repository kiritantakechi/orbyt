"""release/upstream-bump: the upgrade drill, on a configured router.

The router is online, resolves and trusts the emulated internet, and has
a data disk for its local repository. Before the drill it gets the
configuration an administrator would push, with config-push from a
private repository of the test's own: the ISP account, the proxy's
model, WireGuard's key and a share user, and the web interface, DNS,
firewall and traffic accounting as a router in use has them
(general-tests D3). The drill checks that it is still there on the
upgraded slot, and pushes it again to the fresh install it compares the
upgrade with.

The suite ``drill`` (scripts/suite.sh) boots the latest stable release,
where there is one, and upgrades it to the run's build, signed with the
session's keys, or, on main and the bump branches, to the candidate
signed with the production keys.
"""

import hashlib
import json
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.state import differences
from orbyt_tests.sandbox.isp import LOGIN
from orbyt_tests.sandbox.topology import PROXY
from orbyt_tests.services.config import TIME_ZONE, ConfigRepository
from orbyt_tests.services.drill import Drill
from orbyt_tests.services.proxy import BACKEND, PROXY_MODEL, PROXY_MODEL_DIR
from orbyt_tests.services.vpn import key_pair

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.storage import Disk
    from orbyt_tests.model.keys import Keys
    from orbyt_tests.services.online import Online

CAPABILITY = "release/upstream-bump"
SHARE_USER = frozendict({"name": "drill", "password": "drill-secret-1"})
# uci templates beyond the skeleton's, as the maintainer's configuration
# has them, and what each leaves for the drill to find again.
TEMPLATES = frozendict(
    {
        # The web interface on ports of its own, HTTP sent on to HTTPS:
        # the health check must find it there.
        "uhttpd": """
delete uhttpd.main.listen_http
add_list uhttpd.main.listen_http='0.0.0.0:20080'
add_list uhttpd.main.listen_http='[::]:20080'
delete uhttpd.main.listen_https
add_list uhttpd.main.listen_https='0.0.0.0:20443'
add_list uhttpd.main.listen_https='[::]:20443'
set uhttpd.main.redirect_https='1'
""",
        # Every name through the proxy alone, none through the WAN's
        # resolvers, and NXDOMAIN for the names that turn browsers' own
        # DNS and iCloud Private Relay off.
        "dhcp": """
set dhcp.@dnsmasq[0].noresolv='1'
set dhcp.@dnsmasq[0].strictorder='1'
delete dhcp.@dnsmasq[0].server
add_list dhcp.@dnsmasq[0].server='127.0.0.1#5353'
del_list dhcp.@dnsmasq[0].address='/use-application-dns.net/'
add_list dhcp.@dnsmasq[0].address='/use-application-dns.net/'
del_list dhcp.@dnsmasq[0].address='/mask.icloud.com/'
add_list dhcp.@dnsmasq[0].address='/mask.icloud.com/'
del_list dhcp.@dnsmasq[0].address='/mask-h2.icloud.com/'
add_list dhcp.@dnsmasq[0].address='/mask-h2.icloud.com/'
""",
        # No device's DNS, and no IPv6, to the WAN.
        "firewall": """
set firewall.dns_wan=rule
set firewall.dns_wan.name='Reject-DNS-wan'
set firewall.dns_wan.src='*'
set firewall.dns_wan.dest='wan'
set firewall.dns_wan.proto='tcp udp'
set firewall.dns_wan.dest_port='53 853'
set firewall.dns_wan.target='REJECT'
set firewall.ipv6_wan=rule
set firewall.ipv6_wan.name='Reject-IPv6-wan'
set firewall.ipv6_wan.src='*'
set firewall.ipv6_wan.dest='wan'
set firewall.ipv6_wan.family='ipv6'
set firewall.ipv6_wan.proto='all'
set firewall.ipv6_wan.target='REJECT'
""",
        # The containers' and WireGuard's devices counted as the LAN's.
        "nlbwmon": """
del_list nlbwmon.@nlbwmon[0].local_network='10.0.10.0/24'
add_list nlbwmon.@nlbwmon[0].local_network='10.0.10.0/24'
del_list nlbwmon.@nlbwmon[0].local_network='10.0.80.0/24'
add_list nlbwmon.@nlbwmon[0].local_network='10.0.80.0/24'
""",
    }
)
TEMPLATES_SET = frozendict(
    {
        "uci get uhttpd.main.listen_http": "0.0.0.0:20080 [::]:20080",
        "uci get uhttpd.main.listen_https": "0.0.0.0:20443 [::]:20443",
        "uci get uhttpd.main.redirect_https": "1",
        "uci get dhcp.@dnsmasq[0].noresolv": "1",
        "uci get dhcp.@dnsmasq[0].server": "127.0.0.1#5353",
        "uci get dhcp.@dnsmasq[0].address": (
            "/use-application-dns.net/ /mask.icloud.com/ /mask-h2.icloud.com/"
        ),
        "uci get firewall.dns_wan.target": "REJECT",
        "uci get firewall.ipv6_wan.family": "ipv6",
        "uci get nlbwmon.@nlbwmon[0].local_network": "lan 10.0.10.0/24 10.0.80.0/24",
    }
)


def _configuration(workdir: Path) -> tuple[ConfigRepository, dict[str, str]]:
    """Return the drill's configuration and what pushing it sets.

    The values are as the drill records them: each a command on the
    router and what it prints.
    """
    repository = ConfigRepository.create(workdir)
    user, password = LOGIN
    private, _ = key_pair()
    repository.write_secrets(
        {
            "pppoe": {"username": user, "password": password},
            "wireguard": {"private_key": private},
            "smb": {"users": [SHARE_USER]},
            # As the skeleton holds them, for its templates of services
            # that are off: a secret a template names must be there.
            "cloudflare": {"api_token": "", "tunnel_token": ""},
        }
    )
    repository.write_proxy(PROXY_MODEL)
    for config, template in TEMPLATES.items():
        repository.template(config).write_text(template.lstrip(), encoding="utf-8")
    repository.commit("the drill's configuration")
    proxy_sha256 = hashlib.sha256(PROXY_MODEL.encode()).hexdigest()
    zone, offset = TIME_ZONE
    return repository, {
        "uci get network.wan.username": user,
        "uci get network.wan.password": password,
        "uci get network.wg0.private_key": private,
        # The skeleton's time zone, and the clock in it.
        "uci get system.@system[0].zonename": zone,
        "date +%z": offset,
        # SSH by key alone, as the skeleton has it.
        "uci get dropbear.@dropbear[0].PasswordAuth": "off",
        # The proxy's model, with no file beside the pushed one's.
        f"cat {PROXY_MODEL_DIR}/*.toml | sha256sum": f"{proxy_sha256}  -",
        # The backend's configuration, rendered from it at every start:
        # its one node.
        f"grep -c {PROXY[0]} {BACKEND.rendered}": "1",
        # The proxy is on by its backend's links, which keep.d carries.
        f"{BACKEND.service} enabled && echo enabled": "enabled",
        **TEMPLATES_SET,
    }


@pytest.fixture(scope="module")
def drill(
    trusted_ca: Online,
    data_disk: Disk,
    signed_boards: Path,
    release_keys: Keys | None,
    tmp_path_factory: pytest.TempPathFactory,
) -> Drill:
    """Return the drill of the signed build on the configured router.

    The data disk, the local repository's place, is set up before the
    push, as the fresh install takes it in before its push.
    """
    drill = Drill(trusted_ca, signed_boards, release_keys, data_disk)
    drill.push(*_configuration(tmp_path_factory.mktemp("drill")))
    return drill


@spec(CAPABILITY, "A bump merged only after its upgrade drill", "Drill passes")
def test_the_drill_passes(drill: Drill) -> None:
    outcome = drill.run()
    assert outcome.confirmed, outcome
    assert outcome.slot != outcome.base_slot
    assert drill.is_configuration_kept(), json.dumps(drill.pushed)
    upgraded = drill.state()
    drill.install_fresh()
    assert drill.is_configuration_kept(), json.dumps(drill.pushed)
    assert differences(upgraded, drill.state(), ("upgraded", "fresh")) == []


@spec(
    CAPABILITY,
    "A bump merged only after its upgrade drill",
    "Candidate fails the health check",
)
def test_a_failing_candidate_fails_the_drill(drill: Drill, online: Online) -> None:
    del online  # the router the drill runs on
    with drill.failing_check():
        outcome = drill.run()
    assert not outcome.confirmed
    assert outcome.slot == outcome.base_slot  # rolled back
