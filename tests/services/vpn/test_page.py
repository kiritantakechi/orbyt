"""services/vpn: Tailscale's page in a browser, its relays in use.

What the page asks of its backend is answered in the backend's stead
(``stand_in``), so that relays serve and fail on it without a tailnet or
an internet around the router. What the backend itself answers,
test_relays.py, test_login.py and test_tunnels.py have.
"""

import json
from typing import TYPE_CHECKING, cast

import pytest

from orbyt_tests import spec
from orbyt_tests.device.browser import DESKTOP, WINDOWS, answered, stand_in
from orbyt_tests.device.pages import LUCI_TAILSCALE

if TYPE_CHECKING:
    from collections.abc import Mapping

    from playwright.sync_api import Locator, Page, Request

    from orbyt_tests.device.browser import Session
    from orbyt_tests.model.data import JSONObject

CAPABILITY = "services/vpn"
PAGE = "admin/vpn/tailscale"
ADDRESS = "100.64.0.1"
STUN_PORT = "3478"
GRANT = json.dumps(
    {"grants": [{"dst": [ADDRESS], "app": {"tailscale.com/cap/relay": []}}]}, indent=2
)
SELF: Mapping[str, object] = frozendict(
    {
        "name": "orbyt",
        "dns": "orbyt.tailnet.ts.net",
        "addresses": (ADDRESS, "fd7a:115c:a1e0::1"),
        "os": "linux",
        "online": True,
        "seen": None,
        "address": "",
        "peer_relay": "",
        "relay": "orbyt",
        "routes": (),
        "exit_node": False,
        "expiry": None,
    }
)
PEER = frozendict(
    {
        **SELF,
        "name": "laptop",
        "dns": "laptop.tailnet.ts.net",
        "addresses": ("100.64.0.2",),
        "peer_relay": "198.51.100.2:41642",
    }
)
NODE: Mapping[str, object] = frozendict(
    {
        "running": True,
        "state": "Running",
        "logged_in": True,
        "login_url": None,
        "log": (),
        "tailnet": "tailnet.ts.net",
        "self": SELF,
        "health": (),
        "peers": (PEER,),
        "settings": frozendict(
            {
                "hostname": "",
                "routes": (),
                "exit_node": False,
                "accept_routes": False,
                "relay_port": "41642",
                "relay_endpoints": ("198.51.100.2:41642",),
            }
        ),
        "lan": "10.0.0.0/24",
        "relaying": True,
        "grant": GRANT,
    }
)
DERP: Mapping[str, object] = frozendict(
    {
        "settings": frozendict(
            {
                "enabled": True,
                "hostname": "",
                "port": "8443",
                "stun": True,
                "stun_port": STUN_PORT,
                "verify_clients": True,
                "region_id": "900",
                "region_code": "orbyt",
                "region_name": "Orbyt",
            }
        ),
        "running": True,
        "served": frozendict(
            {
                "hostname": "orbyt.derp.internal",
                "port": 8443,
                "stun_port": int(STUN_PORT),
                "pinned": True,
                "sha256": "ab" * 32,
                "not_after": "9999-12-31T23:59:59Z",
            }
        ),
        "wan": frozendict({"ipv4": "198.51.100.2", "ipv6": "2001:db8::2"}),
        "map": frozendict(
            {
                "tailscale": '{\n  "derpMap": {\n    "Regions": {}\n  }\n}',
                "headscale": "regions:\n  900:\n    regionid: 900",
            }
        ),
        "log": ("derper: serving on :8443 with TLS",),
    }
)
LOGGED_OUT = frozendict(
    {"state": "NeedsLogin", "logged_in": False, "self": None, "peers": ()}
)
NO_ADDRESS = frozendict({"wan": frozendict({"ipv4": None, "ipv6": None}), "map": None})
# What keeps peers from a relay that is on: what the backend says then,
# the relay's card and its label.
UNUSABLE = (
    pytest.param(LOGGED_OUT, {}, "Peer Relay", "Waiting for the node", id="no-node"),
    pytest.param(
        {"relaying": False}, {}, "Peer Relay", "Not running", id="relay-without-a-port"
    ),
    pytest.param(
        LOGGED_OUT, {}, "DERP server", "Waiting for the node", id="nobody-to-verify"
    ),
    pytest.param(
        {}, NO_ADDRESS, "DERP server", "No public address", id="wan-not-public"
    ),
    pytest.param(
        {}, {"running": False}, "DERP server", "Not running", id="derper-ended"
    ),
)


def _answers(
    node: Mapping[str, object] = frozendict(), derp: Mapping[str, object] = frozendict()
) -> dict[str, Mapping[str, object]]:
    """Return the backend's answers, with changes to its status."""
    status = {"node": {**NODE, **node}, "derp": {**DERP, **derp}}
    done = answered({"ok": True})
    return {
        f"{LUCI_TAILSCALE} status": answered(status),
        f"{LUCI_TAILSCALE} set": done,
        f"{LUCI_TAILSCALE} derp_set": done,
    }


def _card(page: Page, title: str) -> Locator:
    """Return the relay's card called ``title``."""
    named = page.locator(".page-title").get_by_text(title, exact=True)
    return page.locator(".page-card").filter(has=named)


@spec(
    CAPABILITY,
    "The relays on Tailscale's page",
    "What the tailnet's control server is to know",
)
def test_the_page_gives_the_relays_to_a_control_server(browser: Session) -> None:
    for window in WINDOWS:
        assert browser.visit(PAGE, window, _answers()) == [], str(window)
    with browser.window(DESKTOP) as page, stand_in(page, _answers()):
        browser.draw(page, PAGE)
        for title in ("Peer Relay", "DERP server"):
            _card(page, title).get_by_text("On", exact=True).wait_for()
        _card(page, "DERP server").get_by_text("198.51.100.2:8443").wait_for()
        page.get_by_text("Through Peer Relay at 198.51.100.2:41642").wait_for()
        for title, text in (
            ("Grant for Peer Relay in the tailnet's policy file", GRANT),
            ("DERP map entry for Tailscale's policy file", '"derpMap"'),
            ("DERP map entry for Headscale", "regionid: 900"),
        ):
            snippet = page.locator("details").filter(has_text=title)
            snippet.locator("summary").click()
            assert text in snippet.locator("pre").inner_text()
            snippet.get_by_role("button", name="Copy").click()
            page.get_by_text("Copied.").first.wait_for()
            copied = page.evaluate("() => String(getSelection())")
            assert copied == snippet.locator("pre").inner_text()


@pytest.mark.parametrize(("node", "derp", "title", "label"), UNUSABLE)
@spec(
    CAPABILITY,
    "The relays on Tailscale's page",
    "A relay out of the peers' reach",
)
def test_the_page_says_why_no_peer_uses_a_relay(
    browser: Session,
    node: Mapping[str, object],
    derp: Mapping[str, object],
    title: str,
    label: str,
) -> None:
    with browser.window(DESKTOP) as page, stand_in(page, _answers(node, derp)):
        browser.draw(page, PAGE)
        card = _card(page, title)
        card.get_by_text(label, exact=True).wait_for()
        assert card.get_by_text("On", exact=True).count() == 0


@spec(CAPABILITY, "Relay ports of their own", "One port for both relays on the page")
def test_the_page_applies_what_changed_once_the_ports_differ(browser: Session) -> None:
    asked: list[tuple[str, JSONObject]] = []

    def sent(request: Request) -> None:
        calls = cast("JSONObject | list[JSONObject] | None", request.post_data_json)
        for call in calls if isinstance(calls, list) else [calls or {}]:
            _, backend, operation, arguments = call.get("params", [None] * 4)
            if backend == LUCI_TAILSCALE and operation != "status":
                asked.append((operation, arguments))

    with browser.window(DESKTOP) as page, stand_in(page, _answers()):
        browser.draw(page, PAGE)
        page.on("request", sent)
        tabs = page.locator(".cbi-tabmenu")
        apply = page.get_by_role("button", name="Save & Apply")
        relay_port = page.locator('[data-name="relay_port"] input')
        tabs.get_by_text("Peer Relay").click()
        # STUN has the port: nothing is applied.
        relay_port.fill(STUN_PORT)
        apply.click()
        page.locator(".modal").get_by_text("STUN has this port").wait_for()
        page.locator(".modal button").last.click()
        assert asked == []
        relay_port.fill("41643")
        tabs.get_by_text("DERP server").click()
        page.locator('[data-name="derp_region_name"] input').fill("Home")
        apply.click()
        page.get_by_text("The settings are applied.").wait_for()
    assert asked == [
        ("set", {"settings": {"relay_port": "41643"}}),
        ("derp_set", {"settings": {"region_name": "Home"}}),
    ]
