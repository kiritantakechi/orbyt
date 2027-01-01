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
from orbyt_tests.services.vpn import (
    HEADSCALE_URL,
    RELAY_ENDPOINT,
    RELAY_PORT,
    clear,
    preauth_key,
    register,
    wait_relay_ports,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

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
# The settings a login from the page keeps, the name the page's own.
PAGE_SETTINGS = frozendict(
    {
        **DEFAULTS,
        "hostname": "page-login",
        "routes": (LAN_PREFIX,),
        "relay_port": str(RELAY_PORT),
        "relay_endpoints": (RELAY_ENDPOINT,),
    }
)


def _status(router: Router) -> JSONObject:
    """Return what the page shows of the node."""
    return page_answer(router, LUCI_TAILSCALE, "status")["node"]


def _settings(shown: JSONObject) -> JSONObject:
    """Return the settings the page shows, its lists as tuples."""
    return {
        name: tuple(value) if isinstance(value, list) else value
        for name, value in shown["settings"].items()
    }


@pytest.fixture(scope="module")
def preset(proxy: Online) -> JSONObject:
    """Return what the page shows before the node first logs in."""
    return _status(proxy.router)


@spec(CAPABILITY, "Tailscale's state in the web interface", "A node not logged in")
def test_the_page_says_the_node_is_not_logged_in(preset: JSONObject) -> None:
    assert (preset["running"], preset["state"], preset["logged_in"]) == (
        True,
        "NeedsLogin",
        False,
    )
    assert (preset["self"], preset["peers"], preset["login_url"]) == (None, [], None)
    assert _settings(preset) == DEFAULTS
    # The LAN, which the settings offer to advertise.
    assert preset["lan"] == LAN_PREFIX


def _logged_in(router: Router) -> JSONObject | None:
    """Return Tailscale's page once the node is logged in, connected."""
    shown = _status(router)
    return shown if shown["logged_in"] and shown["state"] == "Running" else None


def _wait_logged_in(router: Router) -> JSONObject:
    """Wait until the node is logged in with the page's settings.

    Its relay then has its port on the WAN.
    """
    shown = until(lambda: _logged_in(router), timeout=BIND_TIMEOUT, what="the login")
    assert _settings(shown) == PAGE_SETTINGS
    wait_relay_ports(router, ("udp", RELAY_PORT))
    return shown


def _is_logged_out(router: Router) -> bool:
    """Return whether the node is logged out."""
    return not _status(router)["logged_in"]


def _log_out(router: Router) -> None:
    """Log the node out from the page, which closes its relay's port."""
    assert page_answer(router, LUCI_TAILSCALE, "logout") == {"ok": True}
    until(lambda: _is_logged_out(router), timeout=BIND_TIMEOUT, what="the logout")
    wait_relay_ports(router)


def _set(router: Router, settings: Mapping[str, object]) -> None:
    """Give the node ``settings`` from the page."""
    answer = page_answer(router, LUCI_TAILSCALE, "set", {"settings": settings})
    assert answer == {"ok": True}


def _login_link(router: Router) -> str:
    """Start a login through a link; return the link."""
    login = {"server": HEADSCALE_URL, "key": ""}
    assert page_answer(router, LUCI_TAILSCALE, "login", login) == {"ok": True}
    return until(
        lambda: _status(router)["login_url"],
        timeout=BIND_TIMEOUT,
        what="the login link",
    )


@pytest.fixture
def node(trusted_ca: Online, preset: JSONObject) -> Iterator[Online]:
    """Give the node the page's settings; log it out in the end."""
    del preset  # read before the first login
    router, network = trusted_ca.router, trusted_ca.network
    clear(network)
    # tailscaled loads the trusted CAs once: after the test CA came.
    router.run("/etc/init.d/tailscale restart")
    until(
        lambda: _status(router)["running"],
        timeout=BIND_TIMEOUT,
        what="tailscaled",
    )
    try:
        _set(router, PAGE_SETTINGS)
        yield trusted_ca
    finally:
        if not _is_logged_out(router):
            router.run("tailscale logout")
        _set(router, DEFAULTS)
        clear(network)


@spec(CAPABILITY, "Tailscale from the web interface", "Logged in and out from the page")
def test_a_node_logged_in_and_out_from_the_page(node: Online) -> None:
    router = node.router
    # Through a link, which the tailnet's administrator opens.
    register(node.network, _login_link(router))
    shown = _wait_logged_in(router)
    assert shown["self"]["name"] == PAGE_SETTINGS["hostname"]
    login = {"server": HEADSCALE_URL, "key": preauth_key(node.network)}
    assert page_answer(router, LUCI_TAILSCALE, "login", login) == {"error": "logged_in"}
    _log_out(router)
    # With an auth key, at once; the key in no log and no file.
    _set(router, PAGE_SETTINGS)
    assert page_answer(router, LUCI_TAILSCALE, "login", login) == {"ok": True}
    _wait_logged_in(router)
    assert login["key"] not in router.run("logread")
    holding = f"find /etc /tmp -type f -exec grep -lF {login['key']} {{}} +"
    assert router.run(f"{holding} || true") == ""
    # What is not a control server's address is refused.
    _log_out(router)
    refused = {"server": "file:///etc/passwd", "key": ""}
    assert page_answer(router, LUCI_TAILSCALE, "login", refused) == {"error": "login"}


@spec(CAPABILITY, "Tailscale from the web interface", "A login given up for another")
def test_a_login_after_one_that_nobody_finished(node: Online) -> None:
    router = node.router
    _login_link(router)  # which nobody opens
    login = {"server": HEADSCALE_URL, "key": preauth_key(node.network)}
    assert page_answer(router, LUCI_TAILSCALE, "login", login) == {"ok": True}
    _wait_logged_in(router)
