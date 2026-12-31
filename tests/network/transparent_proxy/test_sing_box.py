"""network/transparent-proxy: sing-box's own datapath and service.

sing-box takes the LAN side and the router's own traffic with a TUN and
an nftables table that redirects to it. Its service holds the
capabilities of that datapath alone, and removes what a killed sing-box
leaves of it.
"""

import re
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.privileges import daemon, privileges, user_id
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import PROXIED_TARGET, PROXY
from orbyt_tests.services.honk import HONK_PROGRAMS_LEFT
from orbyt_tests.services.proxy import (
    BIND_TIMEOUT,
    LAN_SIDE,
    proxy_pid,
    proxy_stop,
    wait_proxy,
)
from orbyt_tests.services.sing_box import (
    SING_BOX,
    SING_BOX_LEFT,
    SING_BOX_TABLE,
    SING_BOX_TUN,
)
from orbyt_tests.services.targets import fetched, fetched_address

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online

pytestmark = SING_BOX.alone

CAPABILITY = "network/transparent-proxy"
SING_BOX_DATAPATH = "sing-box's TUN takes the LAN side and the router's own traffic"
# Exact capability set retained by sing-box and its wrapper running as
# the dedicated sing-box user: network configuration (TUN, routes,
# policy rules, and nftables), raw and privileged-port sockets, and
# /proc process-name inspection for routing rules.
SING_BOX_CAPABILITIES = frozenset(
    {
        "CAP_NET_ADMIN",
        "CAP_NET_RAW",
        "CAP_NET_BIND_SERVICE",
        "CAP_SYS_PTRACE",
        "CAP_DAC_READ_SEARCH",
    }
)
# Policy-routing rule priorities installed by sing-box's datapath:
# priority 1 for redirect routes, 9000..9002 for mark and router-local
# traffic rules, and 32768..32769 for fallback lookups.
SING_BOX_RULES = (1, 9000, 9001, 9002, 32768, 32769)
# The addresses of sing-box's TUN, where its stack listens for what the
# TUN carries.
SING_BOX_TUN_ADDRESSES = ("172.19.0.1", "[fdfe:dcba:9876::1]")


@spec(CAPABILITY, SING_BOX_DATAPATH, "Check sing-box's datapath")
def test_sing_box_takes_the_lan_side(proxy: Online) -> None:
    router = proxy.router
    # Its TUN up, and its table.
    assert router.returncode(f"{SING_BOX.service} holds") == 0
    # Its table takes what comes in from the LAN side's devices, by
    # name, whether they exist yet or not, and from lo, the router's
    # own.
    prerouting = router.run(f"nft list chain {SING_BOX_TABLE} prerouting")
    (names,) = re.findall(r"iifname != \{ ([^}]*) \}", prerouting)
    assert {name.strip(' "') for name in names.split(",")} == {"lo", *LAN_SIDE}
    # Pre-match decides a new flow in the kernel where the rules can.
    assert (
        router.returncode(f"nft list chain {SING_BOX_TABLE} prerouting_prematch") == 0
    )
    # Its routing rules, after Tailscale's (5210 to 5270), for both
    # families.
    for family in ("-4", "-6"):
        shown = router.run(f"ip {family} rule show")
        priorities = {int(line.split(":", 1)[0]) for line in shown.splitlines()}
        assert set(SING_BOX_RULES) <= priorities, shown
    # And nothing of honk's: one backend at a time.
    assert router.returncode(HONK_PROGRAMS_LEFT) != 0


@spec(CAPABILITY, SING_BOX_DATAPATH, "The WAN after a redial")
def test_sing_box_dials_out_of_the_new_wan(proxy: Online) -> None:
    router = proxy.router
    assert fetched(router, PROXIED_TARGET[0])["address"] == PROXY[0]
    proxy.redial()
    # sing-box follows the default route to the new pppoe-wan.
    until(
        lambda: fetched_address(router, PROXIED_TARGET[0]) == PROXY[0],
        timeout=BIND_TIMEOUT,
        what="the router's traffic through the node after the redial",
    )
    assert proxy.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(
    CAPABILITY,
    "Multipath TCP clients do not wait for sing-box",
    "A Multipath TCP connection to a proxied target",
)
def test_a_multipath_tcp_client_is_proxied_at_once(proxy: Online) -> None:
    seen = proxy.client().probe("mptcp", PROXIED_TARGET[0])
    assert seen["address"] == PROXY[0]
    assert seen["tcpi_total_retrans"] == 0, seen


@spec(CAPABILITY, "Fall back to direct when stopped", "sing-box killed")
def test_a_killed_sing_box_leaves_nothing_behind(proxy_restored: Online) -> None:
    router = proxy_restored.router
    running = proxy_pid(router)
    # A crash: sing-box ends with its table, which redirects TCP to a
    # port nothing listens on then, and its routing rules in place. Its
    # wrapper removes them at once, before procd starts it again 5 s
    # later; verify teardown inside the same SSH shell so another SSH
    # handshake cannot miss the 5 s window.
    router.run(
        f"kill -KILL {running} && tries=0"
        f" && while {SING_BOX_LEFT}; do"
        ' [ "$tries" -lt 20 ] || exit 1; tries=$((tries + 1));'
        " ucode -e 'sleep(200)'; done"
    )
    wait_proxy(router, replacing=running)
    # One sing-box's rules, not two: the dead one's are gone, the one at
    # priority 1 among them, which sing-box itself never finds again.
    for family in ("-4", "-6"):
        shown = router.run(f"ip {family} rule show")
        priorities = [int(line.split(":", 1)[0]) for line in shown.splitlines()]
        assert [rule for rule in priorities if rule in SING_BOX_RULES] == list(
            SING_BOX_RULES
        ), shown


@spec(CAPABILITY, "Fall back to direct when stopped", "sing-box that does not end")
def test_a_sing_box_that_hangs_is_stopped_whole(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    # Held still, it takes no signal but SIGKILL, and its wrapper waits
    # for it: procd kills both, and the stop removes what they leave.
    router.run(f"kill -STOP {proxy_pid(router)}")
    proxy_stop(router)
    assert not proxy_pid(router)
    assert router.returncode(SING_BOX_LEFT) != 0, router.run(SING_BOX.shown)
    assert fetched(router, PROXIED_TARGET[0])["address"] == online.wan_address


@spec(CAPABILITY, "sing-box leaves the firewall alone", "Restart sing-box")
def test_sing_box_leaves_the_firewall_alone(proxy: Online) -> None:
    router = proxy.router
    # A firewall reload adds fw4's rules anew, with other handles.
    before = router.run("nft -a list chain inet fw4 input")
    running = proxy_pid(router)
    router.run(f"{SING_BOX.service} restart")
    wait_proxy(router, replacing=running)
    after = router.run("nft -a list chain inet fw4 input")
    assert re.findall(r"# handle (\d+)", after) == re.findall(r"# handle (\d+)", before)
    # Nor a file of its own where fw4 includes others' rules, beside
    # OpenWrt's (sing-box's would be 0-sing-box-auto-redirect.nft).
    assert SING_BOX.name not in router.run("ls /etc/nftables.d")
    # The firmware's own rules let the TUN's traffic in.
    assert f'iifname "{SING_BOX_TUN}" accept' in after, after


@spec(
    CAPABILITY,
    "sing-box leaves the firewall alone",
    "Reload the firewall while sing-box runs",
)
def test_sing_box_s_table_outlives_a_firewall_reload(proxy: Online) -> None:
    router = proxy.router
    # With its handles, as honk's: a table made anew gets other ones.
    # Its counters count on meanwhile, so the listing leaves them out.
    shown = f"nft --stateless -a list table {SING_BOX_TABLE}"
    before = router.run(shown)
    router.run("fw4 -q reload")
    assert router.run(shown) == before
    assert proxy.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(CAPABILITY, "No other listeners", "Inspect sing-box's sockets")
def test_sing_box_listens_only_for_dns_on_loopback(proxy: Online) -> None:
    router = proxy.router
    listening = router.run("ss -Hlntup | grep '\"sing-box\"' || true")
    local = {line.split()[4] for line in listening.splitlines()}
    # The ports its table redirects to, which its input chain refuses to
    # every connection it did not redirect there.
    refused = set(
        re.findall(
            r"dport (\d+) ct status ! dnat",
            router.run(f"nft list chain {SING_BOX_TABLE} input"),
        )
    )
    assert refused, "no redirect port refused"
    others = {
        address
        for address in local
        if address != "127.0.0.1:5353"
        and address.rpartition(":")[0] not in SING_BOX_TUN_ADDRESSES
        and address.rpartition(":")[2] not in refused
    }
    assert "127.0.0.1:5353" in local, listening
    assert not others, listening


@spec(
    CAPABILITY,
    "sing-box with its datapath's capabilities alone",
    "Inspect sing-box's privileges",
)
def test_sing_box_holds_its_datapath_s_capabilities_alone(proxy: Online) -> None:
    router = proxy.router
    user = user_id(router, SING_BOX.name)
    # The jail's child, the wrapper, and its child, sing-box.
    for pid in (daemon(router, SING_BOX.name), int(proxy_pid(router))):
        held = privileges(router, pid)
        assert held.users == (user,) * 4, pid
        assert held.effective == held.permitted == SING_BOX_CAPABILITIES, pid
        assert held.bounding == held.ambient == SING_BOX_CAPABILITIES, pid
        assert held.no_new_privs, pid
