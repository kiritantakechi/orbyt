"""services/web-terminal: the router's shell in the web interface.

The module's router runs the terminal as the image configures it: the
package's one instance, on the LAN, over plain HTTP. A LAN client holds
sessions as a browser does, over the terminal's WebSocket. A test that
adds a TLS instance gives it and the web server one pair, as an
operator does with an ACME certificate, and takes both away again.
"""

import json
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.poll import until
from orbyt_tests.services import terminal
from orbyt_tests.services.terminal import Pair

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from orbyt_tests.services.datapath import Online

CAPABILITY = "services/web-terminal"
# The sockets the terminal's server listens on, one a line: local
# address and port.
LISTENING = f"netstat -ltnp 2>/dev/null | awk '/{terminal.SERVICE}/ {{ print $4 }}'"
MENU = "/usr/share/luci/menu.d/luci-app-ttyd.json"
VIEWS = "/www/luci-static/resources/view/ttyd"
# LuCI's Simplified Chinese catalogue of the pages.
CATALOGUE = "/usr/lib/lua/luci/i18n/ttyd.zh-cn.lmo"
# The link's text where a page cannot show its terminal, as the
# catalogue translates it.
OWN_TAB = "在新标签页中打开终端"
SHADOW = "/etc/shadow"
SHADOW_KEPT = scratch("shadow.terminal-test")
ROOT_PASSWORD = "terminal-test-Passw0rd"
WRONG_PASSWORD = "not-the-password"
WEB_SERVER = "uci -q get uhttpd.main"
# The LAN's interface taken down and set up again, as a change of its
# configuration does it.
LAN_RESTART = (
    "ubus call network.interface.lan down; sleep 3; ubus call network.interface.lan up"
)
LAN_UP = "ubus call network.interface.lan status"
LAN_TIMEOUT = 120
RENEW_TIMEOUT = 60


@pytest.fixture(scope="module")
def served(online: Online) -> Online:
    """Await the terminal as the image starts it; return its router."""
    terminal.wait_served(online)
    return online


def _refused(online: Online, port: int) -> object:
    """Return what the internet gets at one of the router's ports."""
    return online.network["inet"].probe(
        "connect", online.wan_address, "--port", str(port)
    )["connection"]


@contextmanager
def _tls_instance(online: Online, workdir: Path) -> Generator[tuple[Pair, Path]]:
    """Give the web server and a TLS instance of the terminal one pair.

    Yield the pair and its certificate; put both services back after.
    """
    router = online.router
    pair = Pair(router, workdir)
    before = [
        router.run(f"{WEB_SERVER}.{option}").strip() for option in ("cert", "key")
    ]
    certificate = pair.make()
    router.run(
        f"uci set uhttpd.main.cert={terminal.PAIR[0]}"
        f" && uci set uhttpd.main.key={terminal.PAIR[1]}"
        f" && uci set {terminal.TLS_INSTANCE}={terminal.SERVICE}"
        f" && uci set {terminal.TLS_INSTANCE}.interface=@lan"
        f" && uci set {terminal.TLS_INSTANCE}.command=/bin/login"
        f" && uci set {terminal.TLS_INSTANCE}.port={terminal.TLS_PORT}"
        f" && uci set {terminal.TLS_INSTANCE}.ssl=1"
        f" && uci set {terminal.TLS_INSTANCE}.ssl_cert={terminal.PAIR[0]}"
        f" && uci set {terminal.TLS_INSTANCE}.ssl_key={terminal.PAIR[1]}"
        f" && uci commit && reload_config"
    )
    try:
        until(
            lambda: terminal.TLS_PORT in terminal.instances(router),
            timeout=terminal.SERVED_TIMEOUT,
            what="the TLS instance running",
        )
        yield pair, certificate
    finally:
        router.run(
            f"uci delete {terminal.TLS_INSTANCE}"
            f" && uci set uhttpd.main.cert={before[0]}"
            f" && uci set uhttpd.main.key={before[1]}"
            " && uci commit && reload_config"
        )
        until(
            lambda: terminal.TLS_PORT not in terminal.instances(router),
            timeout=terminal.SERVED_TIMEOUT,
            what="the TLS instance gone",
        )
        pair.remove()


@spec(CAPABILITY, "A terminal on the LAN alone", "Served to the LAN")
def test_a_lan_host_gets_the_terminal(served: Online) -> None:
    router = served.router
    seen = terminal.session(served.client(), router.address, (), terminal.LOGIN)
    assert (seen["page"], seen["session"]) == (200, "reached"), seen
    # One instance, the package's, on the LAN's address alone.
    assert list(terminal.instances(router)) == [terminal.PORT]
    assert router.run(LISTENING).split() == [f"{router.address}:{terminal.PORT}"]


@spec(CAPABILITY, "A terminal on the LAN alone", "Refused from the WAN")
def test_the_internet_is_refused_the_terminal(
    served: Online, tmp_path_factory: pytest.TempPathFactory
) -> None:
    assert _refused(served, terminal.PORT) == "refused"
    with _tls_instance(served, tmp_path_factory.mktemp("terminal")):
        assert _refused(served, terminal.TLS_PORT) == "refused"


@spec(CAPABILITY, "The system's login before the shell", "Root logs in")
def test_root_logs_in_to_its_shell(served: Online) -> None:
    seen = terminal.session(
        served.client(),
        served.router.address,
        ((terminal.LOGIN, "root"), (terminal.PROMPT, terminal.WHOAMI)),
        terminal.ROOT,
    )
    assert seen["session"] == "reached", seen


@spec(CAPABILITY, "The system's login before the shell", "A wrong password")
def test_a_wrong_password_gets_no_shell(served: Online) -> None:
    router = served.router
    client, address = served.client(), router.address
    router.run(f"cp -p {SHADOW} {SHADOW_KEPT}")
    try:
        router.run(f"printf '%s\\n%s\\n' {ROOT_PASSWORD} {ROOT_PASSWORD} | passwd root")
        refused = terminal.session(
            client,
            address,
            ((terminal.LOGIN, "root"), (terminal.ASKED, WRONG_PASSWORD)),
            terminal.REFUSED,
        )
        assert refused["session"] == "reached", refused
        assert terminal.PROMPT not in str(refused["printed"])
        # And the shell after the right one.
        let_in = terminal.session(
            client,
            address,
            (
                (terminal.LOGIN, "root"),
                (terminal.ASKED, ROOT_PASSWORD),
                (terminal.PROMPT, terminal.WHOAMI),
            ),
            terminal.ROOT,
        )
        assert let_in["session"] == "reached", let_in
    finally:
        router.run(f"cp -p {SHADOW_KEPT} {SHADOW} && rm {SHADOW_KEPT}")


@spec(
    CAPABILITY,
    "Served as the web interface is",
    "Over TLS with the web server's certificate",
)
def test_a_tls_instance_serves_the_web_server_s_certificate(
    served: Online, tmp_path_factory: pytest.TempPathFactory
) -> None:
    with _tls_instance(served, tmp_path_factory.mktemp("terminal")) as (_, certificate):
        web = until(
            lambda: _verified(served, terminal.HTTPS_PORT, certificate),
            timeout=RENEW_TIMEOUT,
            what="the web server with the pair",
        )
        shown = until(
            lambda: _verified(served, terminal.TLS_PORT, certificate),
            timeout=RENEW_TIMEOUT,
            what="the terminal with the pair",
        )
        assert shown["serial"] == web["serial"]
        assert shown["status"] == 200
        # The plain instance is still the image's.
        assert set(terminal.instances(served.router)) == {
            terminal.PORT,
            terminal.TLS_PORT,
        }


def _verified(online: Online, port: int, certificate: Path) -> dict[str, object] | None:
    """Return what a LAN client sees at ``port`` once it verifies."""
    seen = terminal.served_certificate(online, port, certificate)
    return seen if seen["verified"] else None


@spec(CAPABILITY, "Served as the web interface is", "A new certificate")
def test_a_new_certificate_is_served(
    served: Online, tmp_path_factory: pytest.TempPathFactory
) -> None:
    router = served.router
    with _tls_instance(served, tmp_path_factory.mktemp("terminal")) as (pair, first):
        old = until(
            lambda: _verified(served, terminal.TLS_PORT, first),
            timeout=RENEW_TIMEOUT,
            what="the terminal with the first pair",
        )
        plain = terminal.instances(router)[terminal.PORT]
        second = pair.make()
        router.run(terminal.ACME_RENEWED)
        new = until(
            lambda: _verified(served, terminal.TLS_PORT, second),
            timeout=RENEW_TIMEOUT,
            what="the terminal with the new pair",
        )
        assert new["serial"] != old["serial"]
        # The instance whose pair changed, and no other, was restarted.
        assert terminal.instances(router)[terminal.PORT] == plain


@spec(CAPABILITY, "Served as the web interface is", "The page follows its scheme")
def test_the_page_chooses_by_its_scheme(served: Online) -> None:
    # The view chooses among the instances by the scheme the page was
    # opened with. What it then shows is seen in a browser
    # (docs/patches.md).
    view = served.router.run(f"cat {VIEWS}/term.js")
    assert "location.protocol" in view
    assert "choose" in view


@spec(
    CAPABILITY, "Served as the web interface is", "No terminal over the page's scheme"
)
def test_the_page_has_words_for_what_it_cannot_show(served: Online) -> None:
    router = served.router
    # The view links to the terminal it cannot frame, in a tab of its
    # own, and the catalogue translates its words.
    assert "_blank" in router.run(f"cat {VIEWS}/term.js")
    assert router.returncode(f"grep -q {OWN_TAB} {CATALOGUE}") == 0


@spec(CAPABILITY, "The terminal restarted when it ends", "The server killed")
def test_a_killed_server_is_back(served: Online) -> None:
    router = served.router
    old = terminal.instances(router)[terminal.PORT]
    router.run(f"kill -9 {old}")
    terminal.wait_served(served, old=old)


@spec(CAPABILITY, "A terminal on the LAN alone", "After the LAN was set up anew")
def test_the_terminal_outlasts_a_restart_of_the_lan(served: Online) -> None:
    router = served.router
    old = terminal.instances(router)[terminal.PORT]
    router.detach(LAN_RESTART)
    # The harness's connection goes with the LAN.
    router.disconnect()
    router.wait_ssh()
    until(
        lambda: json.loads(router.run(LAN_UP))["up"] is True,
        timeout=LAN_TIMEOUT,
        what="the LAN up again",
    )
    # The bridge was made anew, and the server with it: a session is
    # held where the old server would refuse every connection.
    terminal.wait_served(served, old=old)
    assert router.run(LISTENING).split() == [f"{router.address}:{terminal.PORT}"]


@spec(CAPABILITY, "The terminal in the web interface", "The pages")
def test_the_pages_are_in_the_web_interface(served: Online) -> None:
    router = served.router
    menu = json.loads(router.run(f"cat {MENU}"))
    assert {f"admin/services/ttyd/{page}" for page in ("ttyd", "config")} <= set(menu)
    for view in ("term", "config"):
        assert router.returncode(f"[ -s {VIEWS}/{view}.js ]") == 0, view
    assert router.returncode(f"[ -s {CATALOGUE} ]") == 0
