"""services/vpn: the router's login to a tailnet, from LuCI's page.

The page is its backend's operations, called as the page calls them:
what it shows of a node that never logged in, and the node logged in and
out.
The proxy is on, as on a router in use.
"""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_TAILSCALE, page_answer
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.topology import LAN_PREFIX
from orbyt_tests.services.vpn import HEADSCALE_URL, clear, preauth_key, register

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.services.online import Online

CAPABILITY = "services/vpn"
BIND_TIMEOUT = 60
# The settings Tailscale's page shows of a node that never logged in:
# Tailscale's defaults.
DEFAULTS = frozendict(
    {
        "hostname": "",
        "routes": (),
        "exit_node": False,
        "accept_routes": False,
        "relay_port": "",
        "relay_endpoints": (),
    }
)
RELAY_PORT = "41642"
RELAY_ENDPOINTS = ("198.51.100.10:41642",)
# The settings a login from the page keeps, the name the page's own.
PAGE_SETTINGS = frozendict(
    {
        **DEFAULTS,
        "hostname": "page-login",
        "routes": (LAN_PREFIX,),
        "relay_port": RELAY_PORT,
        "relay_endpoints": RELAY_ENDPOINTS,
    }
)
# Where a login from the page writes its auth key while it runs.
LOGIN_KEYS = "/tmp/luci-tailscale-*.key"  # noqa: S108 # on the router
RELAY_UDP_SET = "nft -n list set inet fw4 tailscale_relay_udp"
FIREWALL = "/usr/libexec/orbyt-tailscale-firewall"


def _settings(shown: JSONObject) -> JSONObject:
    """Return ``shown['settings']`` with list fields as tuples."""
    settings = shown["settings"]
    return {
        **settings,
        "routes": tuple(settings["routes"]),
        "relay_endpoints": tuple(settings["relay_endpoints"]),
    }


@pytest.fixture(scope="module")
def preset(proxy: Online) -> JSONObject:
    """Return what the page shows before the node first logs in."""
    return page_answer(proxy.router, LUCI_TAILSCALE, "status")


@spec(CAPABILITY, "Tailscale's state in the web interface", "A node not logged in")
def test_the_page_says_the_node_is_not_logged_in(preset: JSONObject) -> None:
    assert (preset["running"], preset["state"], preset["logged_in"]) == (
        True,
        "NeedsLogin",
        False,
    )
    assert (preset["self"], preset["peers"], preset["login_url"]) == (None, [], None)
    assert _settings(preset) == DEFAULTS
    derp = preset["derp"]
    assert (derp["enabled"], derp["running"], derp["snippets"]) == (
        False,
        False,
        None,
    )
    # The LAN, which the settings offer to advertise.
    assert preset["lan"] == LAN_PREFIX


def _logged_in(router: Router) -> JSONObject | None:
    """Return Tailscale's page once the node is logged in, connected."""
    shown = page_answer(router, LUCI_TAILSCALE, "status")
    return shown if shown["logged_in"] and shown["state"] == "Running" else None


def _is_logged_out(router: Router) -> bool:
    """Return whether the node is logged out."""
    return not page_answer(router, LUCI_TAILSCALE, "status")["logged_in"]


@spec(CAPABILITY, "Tailscale from the web interface", "Logged in and out from the page")
def test_a_node_logged_in_and_out_from_the_page(
    trusted_ca: Online, preset: JSONObject
) -> None:
    del preset  # read before the first login
    router, network = trusted_ca.router, trusted_ca.network
    clear(network)
    # tailscaled loads the trusted CAs once: after the test CA came.
    router.run("/etc/init.d/tailscale restart")
    until(
        lambda: page_answer(router, LUCI_TAILSCALE, "status")["running"],
        timeout=BIND_TIMEOUT,
        what="tailscaled",
    )
    try:
        assert page_answer(router, LUCI_TAILSCALE, "set", PAGE_SETTINGS) == {"ok": True}
        # Through a link, which the tailnet's administrator opens.
        login = {"server": HEADSCALE_URL, "key": ""}
        assert page_answer(router, LUCI_TAILSCALE, "login", login) == {"ok": True}
        url = until(
            lambda: page_answer(router, LUCI_TAILSCALE, "status")["login_url"],
            timeout=BIND_TIMEOUT,
            what="the login link",
        )
        register(network, url)
        shown = until(
            lambda: _logged_in(router), timeout=BIND_TIMEOUT, what="the login"
        )
        assert shown["self"]["name"] == PAGE_SETTINGS["hostname"]
        assert _settings(shown) == PAGE_SETTINGS
        assert RELAY_PORT in router.run(RELAY_UDP_SET)
        assert page_answer(router, LUCI_TAILSCALE, "login", login) == {
            "error": "logged_in"
        }
        assert page_answer(router, LUCI_TAILSCALE, "logout") == {"ok": True}
        until(lambda: _is_logged_out(router), timeout=BIND_TIMEOUT, what="the logout")
        assert RELAY_PORT not in router.run(RELAY_UDP_SET)
        # With an auth key, at once; the key in no file afterwards and
        # never in the log.
        assert page_answer(router, LUCI_TAILSCALE, "set", PAGE_SETTINGS) == {"ok": True}
        key = preauth_key(network)
        login = {"server": HEADSCALE_URL, "key": key}
        assert page_answer(router, LUCI_TAILSCALE, "login", login) == {"ok": True}
        shown = until(
            lambda: _logged_in(router), timeout=BIND_TIMEOUT, what="the key's login"
        )
        assert _settings(shown) == PAGE_SETTINGS
        assert RELAY_PORT in router.run(RELAY_UDP_SET)
        assert router.returncode(f"ls {LOGIN_KEYS}") != 0
        assert key not in router.run("logread")
        # What is not a control server's address is refused.
        assert page_answer(router, LUCI_TAILSCALE, "logout") == {"ok": True}
        until(lambda: _is_logged_out(router), timeout=BIND_TIMEOUT, what="the logout")
        assert RELAY_PORT not in router.run(RELAY_UDP_SET)
        refused = {"server": "file:///etc/passwd", "key": ""}
        assert page_answer(router, LUCI_TAILSCALE, "login", refused) == {
            "error": "login"
        }
    finally:
        if not _is_logged_out(router):
            router.run("tailscale logout")
        page_answer(router, LUCI_TAILSCALE, "set", DEFAULTS)
        router.run(FIREWALL)
        clear(network)
