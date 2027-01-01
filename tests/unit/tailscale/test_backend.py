"""The backend of LuCI's Tailscale page.

Its ucode modules run on a stand-in for the router, whose tailscaled
notes what it is asked for (orbyt_tests.model.fake_tailscale).
"""

import json
from typing import TYPE_CHECKING

import pytest
import yaml

if TYPE_CHECKING:
    from collections.abc import Mapping

    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.model.fake_tailscale import Router, Tailscaled

HOST = "derp.example.com"
UNNAMED = "orbyt.derp.internal"
DIGEST = "ab" * 32
EXIT_ROUTES = ["0.0.0.0/0", "::/0"]
# The preferences of a node that is an exit node and has a Peer Relay.
PREFS = frozendict(
    {
        "Hostname": "router",
        "AdvertiseRoutes": ["10.0.0.0/24", *EXIT_ROUTES],
        "RouteAll": True,
        "RelayServerPort": 41642,
        "RelayServerStaticEndpoints": ["198.51.100.2:41642"],
        "ControlURL": "https://old.example.com",
        "WantRunning": False,
        "LoggedOut": True,
        "CorpDNS": True,
    }
)
# The same as the page's settings.
SETTINGS = frozendict(
    {
        "hostname": "router",
        "routes": ["10.0.0.0/24"],
        "exit_node": True,
        "accept_routes": True,
        "relay_port": "41642",
        "relay_endpoints": ["198.51.100.2:41642"],
    }
)
LAN = {"ipv4-address": [{"address": "10.0.0.1", "mask": 24}]}
SERVED = frozendict(
    {
        "hostname": UNNAMED,
        "port": 8443,
        "stun_port": 3478,
        "pinned": True,
        "sha256": DIGEST,
        "not_after": "9999-12-31T23:59:59Z",
    }
)


def _node(router: Router) -> JSONObject:
    """Return what the page is told of the node."""
    return router.evaluate(
        "import { node_status } from 'luci.tailscale.node';printf('%J', node_status());"
    )


def _derp(router: Router) -> JSONObject:
    """Return what the page is told of the DERP server."""
    return router.evaluate(
        "import { derp_status } from 'luci.tailscale.derp';printf('%J', derp_status());"
    )


def test_a_node_is_shown_with_its_peers_and_settings(
    router: Router, tailscaled: Tailscaled
) -> None:
    router.write("ubus/network.interface.lan.status", json.dumps(LAN))
    tailscaled.says["prefs"] = dict(PREFS)
    tailscaled.relay_port = 41642
    own = {"HostName": "router", "DNSName": "router.example.ts.net."}
    peer = {
        "HostName": "laptop",
        "TailscaleIPs": ["100.64.0.2"],
        "PeerRelay": "198.51.100.2:41642:vni:1",
        "PrimaryRoutes": ["10.1.0.0/24", *EXIT_ROUTES],
    }
    tailscaled.says["status"] = {
        "BackendState": "Running",
        "AuthURL": "javascript:alert(1)",
        "CurrentTailnet": {"Name": "example.ts.net"},
        "Self": {**own, "TailscaleIPs": ["100.64.0.1", "fd7a:115c:a1e0::1"]},
        "Peer": {"nodekey:1": peer},
    }
    shown = _node(router)
    assert (shown["running"], shown["state"], shown["logged_in"]) == (
        True,
        "Running",
        True,
    )
    assert (shown["login_url"], shown["tailnet"]) == (None, "example.ts.net")
    assert (shown["settings"], shown["lan"]) == (SETTINGS, "10.0.0.0/24")
    assert shown["self"]["dns"] == "router.example.ts.net"
    (laptop,) = shown["peers"]
    assert laptop["peer_relay"] == "198.51.100.2:41642"
    assert laptop["routes"] == ["10.1.0.0/24"]
    assert shown["relaying"] is True
    (grant,) = json.loads(shown["grant"])["grants"]
    assert grant == {
        "src": ["*"],
        "dst": ["100.64.0.1"],
        "app": {"tailscale.com/cap/relay": []},
    }


def test_a_node_that_is_not_logged_in_has_no_relay_to_grant(
    router: Router, tailscaled: Tailscaled
) -> None:
    tailscaled.says["status"] = {
        "BackendState": "NeedsLogin",
        "AuthURL": "https://login.example.com/a/1",
        "Self": {"HostName": "router"},
    }
    shown = _node(router)
    assert (shown["logged_in"], shown["self"], shown["grant"]) == (False, None, None)
    assert shown["login_url"] == "https://login.example.com/a/1"
    assert (shown["settings"]["relay_port"], shown["relaying"]) == ("", False)


def test_without_a_tailscaled_nothing_is_asked_of_it(router: Router) -> None:
    assert _node(router) == {"running": False, "log": []}
    for operation in ("login", "logout", "up", "down", "set"):
        assert router.page("node", operation) == {"error": "stopped"}, operation


def test_a_login_keeps_the_settings_that_the_node_has(
    router: Router, tailscaled: Tailscaled
) -> None:
    tailscaled.says["prefs"] = dict(PREFS)
    server = "https://headscale.example.net"
    assert router.page("node", "login", server=server, key="secret") == {"ok": True}
    prefs = {
        **PREFS,
        "ControlURL": server,
        "WantRunning": True,
        "LoggedOut": False,
        "CorpDNS": False,
    }
    assert tailscaled.asked == [
        ("POST", "start", {"AuthKey": "secret", "UpdatePrefs": prefs}),
        ("POST", "login-interactive", None),
    ]
    tailscaled.asked.clear()
    for refused, key in (
        ("file:///etc/passwd", ""),
        ("", "two words"),
        ("", "x" * 513),
    ):
        answer = router.page("node", "login", server=refused, key=key)
        assert answer == {"error": "login"}
    assert tailscaled.asked == []
    tailscaled.refusal = "invalid key"
    answer = router.page("node", "login", server=server, key="secret")
    assert answer == {"error": "login", "output": "invalid key"}


def test_a_node_is_taken_down_and_up_while_it_is_logged_in(
    router: Router, tailscaled: Tailscaled
) -> None:
    assert router.page("node", "down") == {"error": "logged_out"}
    tailscaled.says["status"] = {"BackendState": "Running"}
    assert router.page("node", "login") == {"error": "logged_in"}
    for operation, wanted in (("down", False), ("up", True)):
        assert router.page("node", operation) == {"ok": True}
        changed = {"WantRunning": wanted, "WantRunningSet": True}
        assert tailscaled.asked.pop() == ("PATCH", "prefs", changed)


def test_the_given_settings_change_and_the_others_stay(
    router: Router, tailscaled: Tailscaled
) -> None:
    tailscaled.says["prefs"] = dict(PREFS)
    # Its own port, which tailscaled holds.
    router.listen("udp", 41642, "tailscaled")
    given = {"hostname": "orbyt", "relay_endpoints": ["[2001:db8::2]:41642"]}
    assert router.page("node", "set", settings=given) == {"ok": True}
    ((method, endpoint, changed),) = tailscaled.asked
    assert (method, endpoint) == ("PATCH", "prefs")
    assert changed == {
        "Hostname": "orbyt",
        "HostnameSet": True,
        "AdvertiseRoutes": PREFS["AdvertiseRoutes"],
        "AdvertiseRoutesSet": True,
        "RouteAll": True,
        "RouteAllSet": True,
        "RelayServerPort": 41642,
        "RelayServerPortSet": True,
        "RelayServerStaticEndpoints": ["[2001:db8::2]:41642"],
        "RelayServerStaticEndpointsSet": True,
    }


@pytest.mark.parametrize(("given", "port"), [("", None), ("0", 0), ("41643", 41643)])
def test_peer_relay_takes_a_port_a_random_one_or_none(
    router: Router, tailscaled: Tailscaled, given: str, port: int | None
) -> None:
    tailscaled.says["prefs"] = dict(PREFS)
    assert router.page("node", "set", settings={"relay_port": given}) == {"ok": True}
    ((_, _, changed),) = tailscaled.asked
    assert changed is not None
    assert (changed["RelayServerPort"], changed["RelayServerPortSet"]) == (port, True)


@pytest.mark.parametrize(
    "refused",
    [
        {"hostname": "bad_name"},
        {"hostname": None},
        {"routes": "10.0.0.0/24"},
        {"routes": ["10.0.0.0/33"]},
        {"routes": ["0.0.0.0/0"]},
        {"exit_node": "1"},
        {"relay_port": 41643},
        {"relay_port": "70000"},
        {"relay_port": "080"},
        {"relay_endpoints": ["relay.example.com:41643"]},
        {"relay_endpoints": ["198.51.100.2"]},
        {"relay_endpoints": ["198.51.100.2:0"]},
        {"relay_endpoints": ["[2001:db8::zz]:41643"]},
        {"relay_endpoints": ["2001:db8::2:41643"]},
        {"relay_endpoints": ["198.51.100.2:41643"] * 33},
    ],
    ids=json.dumps,
)
def test_settings_that_do_not_read_change_nothing(
    router: Router, tailscaled: Tailscaled, refused: Mapping[str, object]
) -> None:
    tailscaled.says["prefs"] = dict(PREFS)
    answer = router.page("node", "set", settings=refused)
    assert (answer, tailscaled.asked) == ({"error": "settings"}, [])


def test_peer_relay_is_refused_a_port_in_use(
    router: Router, tailscaled: Tailscaled
) -> None:
    router.listen("udp", 3478, "derper")
    assert router.page("node", "set", settings={"relay_port": "3478"}) == {
        "error": "relay_port",
        "output": "UDP port 3478 is in use by derper",
    }
    assert tailscaled.asked == []


def test_what_tailscaled_refuses_is_said(
    router: Router, tailscaled: Tailscaled
) -> None:
    tailscaled.refusal = "routes overlap"
    assert router.page("node", "set", settings={"hostname": "orbyt"}) == {
        "error": "set",
        "output": "routes overlap",
    }


def test_the_derp_server_s_given_settings_change(router: Router) -> None:
    router.configure(port="8444")
    assert router.page("derp", "derp_set", settings={"enabled": True}) == {"ok": True}
    shown = _derp(router)
    assert (shown["settings"]["port"], shown["served"]["port"]) == ("8444", 8444)
    router.listen("tcp", 80, "uhttpd")
    saved = router.read("etc/config/derper")
    for given, said in (
        ({"port": "80"}, "TCP port 80 is in use by uhttpd"),
        ({"region_id": "899"}, "the setting region_id is not valid"),
        ({"hostname": "bad host"}, "the setting hostname is not valid"),
    ):
        answer = router.page("derp", "derp_set", settings=given)
        assert answer == {"error": "derp_settings", "output": said}
    # Nothing of what is refused stays.
    assert router.read("etc/config/derper") == saved
    assert _derp(router)["served"] == shown["served"]
    # Settings that pass but do not run stay, and the page says why.
    router.command("bin/openssl", "#!/bin/sh\nexit 1\n")
    assert router.page("derp", "derp_set", settings={"hostname": HOST}) == {
        "error": "derp_set",
        "output": f"cannot make a certificate for {HOST}",
    }
    shown = _derp(router)
    assert (shown["settings"]["hostname"], shown["served"]) == (HOST, None)


def test_a_setting_that_does_not_read_is_shown_empty(router: Router) -> None:
    router.configure(port="http", stun="maybe")
    settings = _derp(router)["settings"]
    assert (settings["port"], settings["stun"]) == ("", "")
    assert (settings["region_id"], settings["verify_clients"]) == ("900", True)


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("198.51.100.2", True),
        ("100.63.0.1", True),
        ("172.32.0.1", True),
        ("10.1.2.3", False),
        ("100.64.0.1", False),
        ("100.127.255.1", False),
        ("127.0.0.1", False),
        ("169.254.1.1", False),
        ("172.16.0.1", False),
        ("172.31.255.1", False),
        ("192.168.1.2", False),
        ("2001:db8::2", True),
        ("fe80::1", False),
        ("fd00::1", False),
    ],
)
def test_peers_are_told_a_public_address_of_the_wan(
    router: Router, address: str, *, public: bool
) -> None:
    family = "ipv6" if ":" in address else "ipv4"
    # IPv6 has an interface of its own, unless the line's PPP has both.
    interface = "wan6" if family == "ipv6" else "wan"
    status = {f"{family}-address": [{"address": address, "mask": 24}]}
    router.write(f"ubus/network.interface.{interface}.status", json.dumps(status))
    nothing = {"ipv4": None, "ipv6": None}
    found = _derp(router)["wan"]
    assert found == (nothing | {family: address} if public else nothing)


def _regions(
    router: Router, served: Mapping[str, object], wan: Mapping[str, object]
) -> tuple[JSONObject, JSONObject] | None:
    """Return the server's region in Tailscale's and Headscale's map."""
    config = {"region_id": 901, "region_code": "home", "region_name": 'Home "relay"'}
    entries = router.evaluate(
        "import { derp_map } from 'luci.tailscale.snippets';"
        f"printf('%J', derp_map({json.dumps(config)}, {json.dumps(dict(served))},"
        f" {json.dumps(dict(wan))}));"
    )
    if entries is None:
        return None
    ((number, policy),) = json.loads(entries["tailscale"])["derpMap"]["Regions"].items()
    ((region, headscale),) = yaml.safe_load(entries["headscale"])["regions"].items()
    assert (number, region) == ("901", 901)
    return policy, headscale


def test_the_derp_map_leads_to_a_server_without_a_hostname(router: Router) -> None:
    regions = _regions(router, SERVED, {"ipv4": "198.51.100.2", "ipv6": None})
    assert regions is not None
    policy, headscale = regions
    node = {
        "Name": "901a",
        "RegionID": 901,
        "HostName": UNNAMED,
        "IPv4": "198.51.100.2",
        # Clients do not look up an address that the WAN lacks.
        "IPv6": "none",
        "STUNPort": 3478,
        "DERPPort": 8443,
        "CertName": f"sha256-raw:{DIGEST}",
    }
    assert policy == {
        "RegionID": 901,
        "RegionCode": "home",
        "RegionName": 'Home "relay"',
        "Nodes": [node],
    }
    # Headscale's spells the keys in lower case.
    assert headscale == {
        "regionid": 901,
        "regioncode": "home",
        "regionname": 'Home "relay"',
        "nodes": [{name.lower(): value for name, value in node.items()}],
    }
    assert _regions(router, SERVED, {"ipv4": None, "ipv6": None}) is None


def test_the_derp_map_leads_to_a_hostname_that_acme_vouches_for(
    router: Router,
) -> None:
    served = {**SERVED, "hostname": HOST, "port": 443, "stun_port": None}
    # Its address is DNS's, whatever the WAN has.
    regions = _regions(
        router, {**served, "pinned": False}, {"ipv4": None, "ipv6": None}
    )
    assert regions is not None
    assert regions[0]["Nodes"] == [
        {
            "Name": "901a",
            "RegionID": 901,
            "HostName": HOST,
            "STUNPort": -1,
            "DERPPort": 443,
        }
    ]
