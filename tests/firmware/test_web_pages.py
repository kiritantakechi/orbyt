"""firmware/web-pages: custom LuCI pages in the web interface.

Custom pages ship as LuCI apps — one per external service, one for
Orbyt's built-in tools, one for the proxy engine regardless of active
backend, and one shared library (``luci-lib-page``) providing common
layout styles and command helpers. Tests inspect package layouts and
translation catalogues in the feed, verify installed ACL grants, ubus
operations, and theme CSS variables on the router, and exercise
unread-state and reboot-tracking flows in a browser against mocked ubus
responses. Visual layout and interactive polish are recorded in
``verified-elsewhere.toml``, while feature-specific page scenarios live
in each capability's test module.
"""

import json
import re
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from orbyt_tests import spec
from orbyt_tests.device.browser import (
    CUT_BUTTONS,
    DESKTOP,
    LUCI,
    NO_SESSION,
    PHONE,
    TIMED_OUT,
    UBUS,
    WIDTHS,
    WINDOWS,
    answered,
    stand_in,
)
from orbyt_tests.device.pages import (
    LUCI_EINAT,
    LUCI_ORBYT,
    LUCI_ORBYT_PROXY,
    LUCI_TAILSCALE,
    ORBYT_TERMINAL,
    page_answer,
)
from orbyt_tests.device.paths import scratch
from orbyt_tests.device.router import ACCESS_DENIED
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import FEED_DIR, TESTS_DIR
from orbyt_tests.sandbox.netprobe.terminal import NULL_SESSION
from orbyt_tests.sandbox.oci import extract_root

if TYPE_CHECKING:
    from collections.abc import Mapping

    from playwright.sync_api import ConsoleMessage, Error, Page

    from orbyt_tests.device.browser import Session, Window
    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject

CAPABILITY = "firmware/web-pages"
LUCI_DIR = FEED_DIR / "luci"
# Shared library providing view rendering and backend command helpers.
LIBRARY = LUCI_DIR / "luci-lib-page"
VIEWS_USE = "'require page';"
BACKENDS_USE = "from 'luci.page';"
# Installed Simplified Chinese catalogue path and rpcd ACL directory.
ROUTER_CATALOGUES = "/usr/lib/lua/luci/i18n"
GRANTS = "usr/share/rpcd/acl.d"
# Directory where LuCI reads per-package menu definitions.
MENU = "usr/share/luci/menu.d"
# Shared page layout stylesheet referenced by each menu entry; the web
# terminal links xterm.js's cell stylesheet instead.
STYLESHEET = "page.css"
EMULATOR_PAGE = "orbyt/terminal"
EMULATOR_STYLESHEET = "xterm/xterm.css"
# What would give a page a style beside it: a link, a style element, a
# style attribute in markup or among E()'s attributes, a style set from
# a script.
STYLES = (
    re.compile(r"<style\b|\bstylesheet\b", re.IGNORECASE),
    re.compile(r"\bstyle\s*=|['\"]?\bstyle['\"]?\s*:"),
    re.compile(r"\.style\b|\bcssText\b"),
)
# A string a view or a module translates: _('...') or _("...").
TRANSLATED = re.compile(r"""\b_\(\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")""")
# An operation of a backend in ubus's verbose list: its name and
# arguments, one to a line.
OPERATION = re.compile(r'^\s+"(\w+)":\{', re.MULTILINE)
# The one style a page sets: how far a progress bar is, as LuCI's own
# status pages do.
PROGRESS = "'style': `width:${percent}%`"
# A color written out, and a property taken: every one is a theme's but
# the stylesheet's own.
COLOR = re.compile(
    r"#[0-9a-f]{3,8}\b|\b(?:rgb|hsl|hwb|lab|lch|oklab|oklch|color|color-mix)a?\(",
    re.IGNORECASE,
)
PROPERTY_TAKEN = re.compile(r"var\((--[\w-]+)")
PROPERTY_SET = re.compile(r"(--[\w-]+)\s*:")
THEMES = ("corona", "bootstrap")
# What a page may do with an object a daemon makes for each of its
# sessions, below the daemon's own: follow it.
SUBSCRIBE = ":subscribe"
# The test modules, and the calls that reach an object as a page does: a
# backend's answer, or any call in the session of a LuCI login.
TEST_MODULES = "[a-z]*/**/test_*.py"
CALLED_AS_A_PAGE = ("page_answer(", "luci_session(")
# The tool that reads the slots for their page, and one that hangs in
# its place, by its process' command line.
SLOT_TOOL = "/usr/sbin/orbyt-slot"
SLOT_TOOL_ASIDE = scratch("orbyt-slot")
HANGS = "sleep 3599"
HANGING = f"pgrep -fx '{HANGS}'"
# A process whose last argument reads as the end of a line of top's: its
# state, its memory, its shares and a command line of its own.
FORGED = "forged"
FORGER = f"sh -c 'sleep 60;:' 'S   1 0% 0% {FORGED}'"
# How long a page's calls have to start the tool, and how long another
# page's has to be answered: far less than the 30 s that rpcd gives one.
ASKED_TIMEOUT = 30
OTHER_PAGE_TIMEOUT = 15
# The pages in the browser: the slots' and the releases', what a page
# says of a state it cannot read, the dialog it follows a reboot in, and
# its notification that there was none.
SLOTS_PAGE = f"{LUCI}admin/system/orbyt-slots"
RELEASES_PAGE = f"{LUCI}admin/system/orbyt-releases"
UNREAD = '.page-summary[data-tone="bad"]'
REBOOTING = ".modal .spinning"
STAYED = ".alert-message.danger"
# A name that would run a script if a page took it as markup, the image
# it would load even if the page soon replaces it, and its element.
IMAGE = "/name-with-markup"
MARKUP = f"<img src={IMAGE} onerror=1>"
ELEMENT = "img[onerror]"
# A LAN host of that name, in the answers of the router that hold it:
# the hints of hosts' names, the port mappings and nlbwmon's records,
# which a page has from a CGI program.
HOST = "02:00:00:00:00:66"
HOST_ADDRESS = "10.0.0.66"
HOST_NAMED = frozendict(
    {
        "luci getProcessList": answered(
            {
                "result": (
                    {
                        "PID": "1",
                        "USER": MARKUP,
                        "COMMAND": MARKUP,
                        "%CPU": "0%",
                        "%MEM": "0%",
                    },
                )
            }
        ),
        "luci-rpc getHostHints": answered(
            {HOST: {"name": MARKUP, "ipaddrs": (HOST_ADDRESS,), "ip6addrs": ()}}
        ),
        "luci.upnp get_status": answered(
            {
                "rules": (
                    {
                        "host_hint": MARKUP,
                        "intaddr": HOST_ADDRESS,
                        "intport": 80,
                        "extport": 8080,
                        "proto": "TCP",
                        "descr": "web",
                    },
                )
            }
        ),
    }
)
TRAFFIC = re.compile(r"/cgi-exec\b")
TRAFFIC_RECORDS = frozendict(
    {
        "periods": (),
        "columns": (
            "family",
            "mac",
            "ip",
            "layer7",
            "conns",
            "rx_bytes",
            "rx_pkts",
            "tx_bytes",
            "tx_pkts",
        ),
        "data": ((4, HOST, HOST_ADDRESS, "HTTPS", 1, 1, 1, 1, 1),),
    }
)
# The host in the list of nlbwmon's page, which shows its details.
TRAFFIC_HOST = f'#host-data a[href="#{HOST}"][data-col="ip"]'
LATE_ANSWERS = 3
TAILSCALE_PAGE = "admin/vpn/tailscale"
DERP_CERT = "sha256-raw:" + "ab" * 32
TAILSCALE_SNIPPET = (
    '{\n  "derpMap": {\n    "Regions": {\n      "900": {}\n    }\n  }\n}'
)
HEADSCALE_SNIPPET = 'regions:\n  900:\n    regioncode: "orbyt"'
TAILSCALE_STATUS: Mapping[str, object] = frozendict(
    {
        "running": True,
        "state": "Running",
        "logged_in": True,
        "login_url": None,
        "log": ("tailscaled: ready",),
        "tailnet": "orbyt.ts.net",
        "self": frozendict(
            {
                "name": "orbyt",
                "dns": "orbyt.tailnet.ts.net",
                "addresses": ("100.64.0.1", "fd7a:115c:a1e0::1"),
                "os": "linux",
                "online": True,
                "seen": None,
                "address": "",
                "peer_relay": "",
                "relay": "orbyt",
                "routes": ("10.0.0.0/24",),
                "exit_node": True,
                "expiry": None,
            }
        ),
        "health": (),
        "peers": (
            frozendict(
                {
                    "name": "laptop",
                    "dns": "laptop.tailnet.ts.net",
                    "addresses": ("100.64.0.2",),
                    "os": "linux",
                    "online": True,
                    "seen": None,
                    "address": "",
                    "peer_relay": "198.51.100.2:41642",
                    "relay": "orbyt",
                    "routes": (),
                    "exit_node": False,
                    "expiry": None,
                }
            ),
        ),
        "settings": frozendict(
            {
                "hostname": "orbyt",
                "routes": ("10.0.0.0/24",),
                "exit_node": True,
                "accept_routes": False,
                "relay_port": "41642",
                "relay_endpoints": ("198.51.100.2:41642",),
            }
        ),
        "lan": "10.0.0.0/24",
        "derp": frozendict(
            {
                "enabled": True,
                "running": True,
                "hostname": "orbyt.derp.internal",
                "configured_hostname": "",
                "port": 8443,
                "stun": True,
                "stun_port": 3478,
                "verify_clients": True,
                "region_id": 900,
                "region_code": "orbyt",
                "region_name": "Orbyt",
                "mode": "self_signed",
                "cert_name": DERP_CERT,
                "sha256": "ab" * 32,
                "not_after": "2028-01-31T00:00:00Z",
                "wan": frozendict({"ipv4": "198.51.100.2", "ipv6": "2001:db8::2"}),
                "snippets": frozendict(
                    {
                        "tailscale": TAILSCALE_SNIPPET,
                        "headscale": HEADSCALE_SNIPPET,
                    }
                ),
                "log": ("derper: serving TLS on :8443",),
            }
        ),
        "conflicts": frozendict(
            {
                "tcp": frozendict({"22": "dropbear", "53": "dnsmasq", "80": "uhttpd"}),
                "udp": frozendict({"53": "dnsmasq", "41641": "tailscale"}),
                "ranges": (
                    frozendict({"low": 20000, "high": 29999, "owner": "einat"}),
                ),
            }
        ),
    }
)


@dataclass(frozen=True, slots=True)
class App:
    """One of the image's LuCI apps, named after the software it drives.

    ``backend`` is its ubus object, ``reading`` the operation its first
    page reads, ``configurations`` the uci configurations its settings
    edit, ``daemons`` the objects of its software's own daemons that a
    page calls itself, each with an object of each of its sessions
    below it.
    """

    software: str
    backend: str
    reading: str
    configurations: frozenset[str]
    daemons: frozenset[str] = frozenset()

    @property
    def objects(self) -> frozenset[str]:
        """Return the objects the app's grant names."""
        sessions = {f"{daemon}.*" for daemon in self.daemons}
        return frozenset({self.backend, *self.daemons, *sessions})

    @property
    def package(self) -> str:
        """Return the app's package, which is also its access grant."""
        return f"luci-app-{self.software}"

    @property
    def directory(self) -> Path:
        """Return the app's package in the feed."""
        return LUCI_DIR / self.package

    @property
    def resources(self) -> Path:
        """Return the app's scripts, as LuCI serves them."""
        return self.directory / "htdocs" / "luci-static" / "resources"

    @property
    def menu(self) -> Path:
        """Return the app's menu entries."""
        return self.directory / "root/usr/share/luci/menu.d" / f"{self.package}.json"

    @property
    def grant(self) -> Path:
        """Return the app's access grant."""
        return self.directory / "root" / GRANTS / f"{self.package}.json"

    @property
    def service(self) -> Path:
        """Return the app's rpcd backend."""
        return self.directory / "root/usr/share/rpcd/ucode" / self.backend


APPS = (
    App(
        "orbyt",
        LUCI_ORBYT,
        "slots",
        frozenset({"orbyt-ab", "orbyt-sync"}),
        frozenset({ORBYT_TERMINAL}),
    ),
    App("tailscale", LUCI_TAILSCALE, "status", frozenset()),
    App("einat", LUCI_EINAT, "status", frozenset({"einat"})),
    App("orbyt-proxy", LUCI_ORBYT_PROXY, "status", frozenset()),
)
PACKAGES = (*(app.directory for app in APPS), LIBRARY)
BY_SOFTWARE = pytest.mark.parametrize("app", APPS, ids=lambda app: app.software)
BY_PACKAGE = pytest.mark.parametrize("package", PACKAGES, ids=lambda path: path.name)


def _files(package: Path) -> dict[str, str]:
    """Return the package's files but its catalogues, by their paths."""
    return {
        str(path.relative_to(package)): path.read_text(encoding="utf-8")
        for path in package.rglob("*")
        if path.is_file() and "po" not in path.relative_to(package).parts
    }


def _served(router: Router, path: str) -> str:
    """Return a stylesheet the router serves, without its comments."""
    status, body = router.http(f"/luci-static/{path}")
    assert status == HTTPStatus.OK, (path, status)
    return re.sub(r"/\*.*?\*/", "", body, flags=re.DOTALL)


def _catalogues(package: Path) -> tuple[Path, Path]:
    """Return the package's template and Simplified Chinese catalogue.

    Each is named after what follows the package's kind, as luci.mk
    names its translations' package: page of luci-lib-page.
    """
    name = package.name.split("-", 2)[2]
    return (
        package / "po" / "templates" / f"{name}.pot",
        package / "po" / "zh_Hans" / f"{name}.po",
    )


def _translatable(package: Path) -> set[str]:
    """Return the strings of the package's scripts and menu."""
    found: set[str] = set()
    for path in package.rglob("*.js"):
        for single, double in TRANSLATED.findall(path.read_text(encoding="utf-8")):
            found.add(re.sub(r"\\(.)", r"\1", single or double))
    for path in package.glob(f"root/{MENU}/*.json"):
        menu = json.loads(path.read_text(encoding="utf-8"))
        found |= {entry["title"] for entry in menu.values()}
    return found


def _translations(catalogue: Path) -> dict[str, str]:
    """Return a catalogue's translations, by the string they translate.

    Each msgid and msgstr is on one line, as luci.mk's scanner writes
    them.
    """
    text = catalogue.read_text(encoding="utf-8")
    return {
        json.loads(msgid): json.loads(msgstr)
        for msgid, msgstr in re.findall(
            r'^msgid (".*")\nmsgstr (".*")$', text, flags=re.MULTILINE
        )
        if msgid != '""'
    }


def _grant(app: App) -> JSONObject:
    """Return the app's access grant, by its group."""
    return json.loads(app.grant.read_text(encoding="utf-8"))


def _operations(router: Router, path: str) -> set[str]:
    """Return the operations of ``path``, as ubus lists them."""
    return set(OPERATION.findall(router.run(f"ubus -v list {path}")))


def _granted(app: App) -> dict[str, set[str]]:
    """Return the operations the app's grant names, by object.

    That is of each object its pages call: the backend and the
    software's daemons. A session's object below a daemon is followed,
    not called; the grant names its subscription alone.
    """
    grants = _grant(app)[app.package]
    return {
        path: {
            operation
            for kind in ("read", "write")
            for operation in grants[kind].get("ubus", {}).get(path, [])
        }
        for path in {app.backend, *app.daemons}
    }


def _names(text: str, name: str) -> bool:
    """Return whether ``text`` holds ``name`` whole.

    Not as the start of a longer name: luci.orbyt is not in
    luci.orbyt-proxy, LUCI_ORBYT not in LUCI_ORBYT_PROXY.
    """
    return re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", text) is not None


def _calling(path: str) -> list[str]:
    """Return the test modules calling ``path`` as a page does.

    A module names the object by its constant in device.pages: a
    backend's LUCI_<SOFTWARE>, a daemon's after its own name.
    """
    constant = re.sub(r"[.-]", "_", path.upper())
    texts = (
        module.read_text(encoding="utf-8") for module in TESTS_DIR.glob(TEST_MODULES)
    )
    return [
        text
        for text in texts
        if _names(text, constant) and any(call in text for call in CALLED_AS_A_PAGE)
    ]


@spec(CAPABILITY, "One LuCI app for each software", "The apps in the feed")
@BY_SOFTWARE
def test_each_app_is_its_software_s_own(app: App) -> None:
    # The feed's apps are these, each in LuCI's own layout, every part
    # named after its software.
    assert {path.name for path in LUCI_DIR.glob("luci-app-*")} == {
        other.package for other in APPS
    }
    named = [app.menu, app.grant, app.service, *_catalogues(app.directory)]
    assert [path.name for path in named if not path.is_file()] == []
    # Its views under view/<software>/, a module of its own under
    # <software>/.
    scripts = [path.relative_to(app.resources) for path in app.resources.rglob("*.js")]
    assert scripts
    assert [
        str(script)
        for script in scripts
        if script.parts[:2] != ("view", app.software)
        and script.parts[0] != app.software
    ] == []
    menu = json.loads(app.menu.read_text(encoding="utf-8"))
    assert menu
    for entry in menu.values():
        assert entry["action"]["path"].split("/")[0] == app.software, entry
        assert entry["depends"]["acl"] == [app.package], entry
    grant = _grant(app)
    assert set(grant) == {app.package}
    assert {
        backend
        for kind in ("read", "write")
        for backend in grant[app.package][kind].get("ubus", {})
    } == app.objects
    # Nothing of another app: its module, its backend, its grant.
    others = [other for other in APPS if other != app]
    found = {
        path: name
        for path, text in _files(app.directory).items()
        for other in others
        for name in (other.backend, other.package, f"'require {other.software}")
        if _names(text, name)
    }
    assert found == {}


@spec(CAPABILITY, "One library for what the apps share", "The library in the feed")
def test_what_the_apps_share_is_one_library() -> None:
    assert list(LUCI_DIR.glob("luci-lib-*")) == [LIBRARY]
    # Its two modules and its stylesheet, and no page, backend or grant.
    assert _files(LIBRARY).keys() == {
        "Makefile",
        f"htdocs/luci-static/resources/{STYLESHEET}",
        "htdocs/luci-static/resources/page.js",
        "ucode/page.uc",
    }
    assert [path.name for path in _catalogues(LIBRARY) if not path.is_file()] == []
    for app in APPS:
        files = _files(app.directory)
        assert _names(files["Makefile"], LIBRARY.name), app.software
        assert any(VIEWS_USE in text for text in files.values()), app.software
        assert any(BACKENDS_USE in text for text in files.values()), app.software


@spec(CAPABILITY, "One stylesheet in the theme's colors", "The pages' files")
@BY_PACKAGE
def test_the_pages_bring_no_style_of_their_own(package: Path) -> None:
    files = _files(package)
    assert files
    sheets = [path for path in files if path.endswith(".css")]
    assert [Path(path).name for path in sheets] == (
        [STYLESHEET] if package == LIBRARY else []
    )
    scripts = {
        name: text.replace(PROGRESS, "")
        for name, text in files.items()
        if name not in sheets
    }
    found = {
        name: match.group(0)
        for name, text in scripts.items()
        for pattern in STYLES
        if (match := pattern.search(text))
    }
    assert found == {}


@spec(CAPABILITY, "One stylesheet in the theme's colors", "The menu's links")
@BY_SOFTWARE
def test_every_page_links_the_shared_stylesheet(app: App) -> None:
    menu = json.loads(app.menu.read_text(encoding="utf-8"))
    linked = {entry["action"]["path"]: entry.get("css") for entry in menu.values()}
    assert linked == {
        page: EMULATOR_STYLESHEET if page == EMULATOR_PAGE else STYLESHEET
        for page in linked
    }


@spec(CAPABILITY, "One stylesheet in the theme's colors", "Colors of both themes")
def test_the_shared_stylesheet_takes_the_themes_colors(router: Router) -> None:
    sheet = _served(router, f"resources/{STYLESHEET}")
    assert COLOR.findall(sheet) == []
    taken = set(PROPERTY_TAKEN.findall(sheet)) - set(PROPERTY_SET.findall(sheet))
    assert taken
    for theme in THEMES:
        given = set(PROPERTY_SET.findall(_served(router, f"{theme}/cascade.css")))
        assert taken - given == set(), theme


@spec(CAPABILITY, "A menu in one case", "The menu's entries")
def test_every_entry_of_the_menu_starts_with_a_capital(
    emulation_dir: Path, tmp_path: Path
) -> None:
    root = extract_root(emulation_dir / "disk.raw", tmp_path / "root")
    titles = {
        f"{path.name}: {node}": str(entry["title"])
        for path in sorted((root / MENU).glob("*.json"))
        for node, entry in json.loads(path.read_text(encoding="utf-8")).items()
        if entry.get("title")
    }
    assert titles
    assert {node: title for node, title in titles.items() if title[0].islower()} == {}


@spec(CAPABILITY, "Simplified Chinese", "Every string translated")
@BY_PACKAGE
def test_every_string_of_the_pages_is_translated(router: Router, package: Path) -> None:
    strings = _translatable(package)
    _, catalogue = _catalogues(package)
    translations = _translations(catalogue)
    assert strings
    assert sorted(strings - translations.keys()) == []
    assert sorted(text for text in strings if not translations[text].strip()) == []
    # A translation of a string no page shows any longer is stale; an
    # app's grant's description is LuCI's scanner's too.
    descriptions = {
        str(_grant(app)[app.package]["description"])
        for app in APPS
        if app.directory == package
    }
    assert sorted(translations.keys() - strings - descriptions) == []
    installed = f"{ROUTER_CATALOGUES}/{catalogue.stem}.zh-cn.lmo"
    assert router.returncode(f"test -s {installed}") == 0


@spec(CAPABILITY, "Fixed operations for a logged-in administrator", "Without a session")
@BY_SOFTWARE
def test_every_operation_is_refused_without_a_session(router: Router, app: App) -> None:
    answers = {}
    for path in sorted({app.backend, *app.daemons}):
        operations = _operations(router, path)
        assert operations, path
        answers |= {
            f"{path} {operation}": router.ubus(NULL_SESSION, path, operation)[0]
            for operation in sorted(operations)
        }
    assert {
        operation: status
        for operation, status in answers.items()
        if status != ACCESS_DENIED
    } == {}


@spec(CAPABILITY, "Fixed operations for a logged-in administrator", "The grants")
@BY_SOFTWARE
def test_the_grants_name_the_operations_and_the_configurations(
    router: Router, app: App
) -> None:
    acl = json.loads(router.run(f"cat /{GRANTS}/{app.package}.json"))
    assert set(acl) == {app.package}
    grants = acl[app.package]
    granted: dict[str, set[str]] = {}
    for kind in ("read", "write"):
        assert set(grants[kind]) <= {"ubus", "uci"}, grants[kind]
        assert set(grants[kind].get("ubus", {})) <= app.objects, grants[kind]
        assert set(grants[kind].get("uci", [])) == app.configurations, grants[kind]
        for path, operations in grants[kind].get("ubus", {}).items():
            granted.setdefault(path, set()).update(operations)
    # Every operation of the backend and of the daemons, and of their
    # sessions' objects only following them.
    assert granted == {
        path: _operations(router, path) for path in {app.backend, *app.daemons}
    } | {f"{daemon}.*": {SUBSCRIBE} for daemon in app.daemons}
    # A logged-in administrator's page is answered.
    answer = page_answer(router, app.backend, app.reading)
    assert answer
    assert answer.get("error") is None, answer


@spec(CAPABILITY, "Every operation of the pages tested", "An operation no test calls")
@BY_SOFTWARE
def test_every_operation_of_the_pages_has_a_test(app: App) -> None:
    granted = _granted(app)
    assert all(granted.values()), granted
    # The operation's name as a string, not a call: a test may loop
    # over operations.
    assert [
        f"{path} {operation}"
        for path, operations in sorted(granted.items())
        for operation in sorted(operations)
        if not any(f'"{operation}"' in text for text in _calling(path))
    ] == []


@spec(CAPABILITY, "A page answers while a command runs", "A command that hangs")
def test_a_command_that_hangs_holds_up_no_other_page(router: Router) -> None:
    router.run(
        f"mv {SLOT_TOOL} {SLOT_TOOL_ASIDE}"
        f" && printf '#!/bin/sh\nexec {HANGS}\n' >{SLOT_TOOL}"
        f" && chmod 755 {SLOT_TOOL}"
    )
    try:
        asked = f"ubus call {LUCI_ORBYT} slots"
        router.detach(f"{asked} & {asked}")
        until(
            lambda: router.returncode(HANGING) == 0,
            timeout=ASKED_TIMEOUT,
            what="the slots' tool started",
        )
        assert page_answer(router, LUCI_ORBYT, "releases", timeout=OTHER_PAGE_TIMEOUT)
        # Both calls wait for one run of it.
        assert len(router.run(HANGING).splitlines()) == 1
    finally:
        router.run(f"mv {SLOT_TOOL_ASIDE} {SLOT_TOOL}; pkill -fx '{HANGS}' || true")
    assert page_answer(router, LUCI_ORBYT, "slots")["slot"]


def _check_tailscale_window(browser: Session, window: Window) -> None:
    """Verify Tailscale's summary, DERP snippets, copy, and tabs."""
    problems: list[str] = []

    def logged(message: ConsoleMessage) -> None:
        if message.type == "error" and not message.text.startswith(
            "Failed to load resource"
        ):
            problems.append(f"logged: {message.text}")

    def raised(error: Error) -> None:
        problems.append(f"raised: {error.message}")

    def crashed(_: Page) -> None:
        problems.append("crashed")

    answers = {f"{LUCI_TAILSCALE} status": answered(TAILSCALE_STATUS)}
    with browser.window(window) as page, stand_in(page, answers):
        page.on("console", logged)
        page.on("pageerror", raised)
        page.on("crash", crashed)
        browser.draw(page, TAILSCALE_PAGE)
        page.get_by_text("Connected to orbyt.ts.net").wait_for()
        page.get_by_text("Relay server (DERP)").wait_for()
        page.get_by_text("Relaying on TCP port 8443").wait_for()

        # Switch between Tailscale JSON and Headscale YAML snippet tabs.
        active_panel = page.locator('.page-snippets [role="tabpanel"]:not([hidden])')
        assert "derpMap" in active_panel.inner_text()
        headscale_tab = page.locator(
            '.page-snippets [role="tab"]', has_text="Headscale (YAML)"
        )
        headscale_tab.click()
        assert headscale_tab.get_attribute("aria-selected") == "true"
        assert "regioncode" in active_panel.inner_text()
        tailscale_tab = page.locator(
            '.page-snippets [role="tab"]', has_text="Tailscale (JSON)"
        )
        tailscale_tab.click()
        assert tailscale_tab.get_attribute("aria-selected") == "true"
        assert "derpMap" in active_panel.inner_text()

        # Copy the active snippet and verify transient Copied feedback.
        page.locator(".page-snippets .page-copy-button").click()
        page.locator(".page-snippets .page-copy-tip", has_text="Copied").wait_for()
        assert (
            page.locator(".page-snippets .page-copy-button[data-copied]").count() == 1
        )

        # Switch across all three settings tabs.
        page.wait_for_selector(".cbi-tabmenu > li > a")
        assert page.locator(".cbi-tabmenu > li > a").all_inner_texts() == [
            "Node & routes",
            "Peer relay",
            "DERP server",
        ]
        for label, tab_id in (
            ("Peer relay", "peer_relay"),
            ("DERP server", "derp"),
            ("Node & routes", "node"),
        ):
            page.locator(".cbi-tabmenu > li > a", has_text=label).click()
            page.wait_for_selector(f'[data-tab="{tab_id}"][data-tab-active="true"]')

        drawn, inner = cast("list[int]", page.evaluate(WIDTHS))
        assert drawn <= inner, (str(window), drawn, inner)
        assert page.evaluate(CUT_BUTTONS) == [], str(window)
    assert problems == [], (str(window), problems)


@spec(CAPABILITY, "A page whose state cannot be read", "A first reading that fails")
def test_a_page_says_that_its_state_cannot_be_read(browser: Session) -> None:
    answers = {f"{LUCI_ORBYT} slots": TIMED_OUT}
    with browser.window(PHONE) as page, stand_in(page, answers):
        page.goto(f"{browser.base}{SLOTS_PAGE}")
        page.wait_for_selector(UNREAD)
        # It keeps trying, and shows the state once it is read.
        answers.clear()
        page.wait_for_selector(UNREAD, state="detached")
        page.wait_for_selector(".page-card")
    for window in WINDOWS:
        _check_tailscale_window(browser, window)


@spec(CAPABILITY, "A reboot followed", "A reboot that does not come")
def test_a_page_says_that_the_router_did_not_reboot(
    router: Router, browser: Session
) -> None:
    state = page_answer(router, LUCI_ORBYT, "releases") | {
        "mounted": True,
        "current": "v1",
        "log": [],
    }
    answers = {
        f"{LUCI_ORBYT} releases": answered(state),
        f"{LUCI_ORBYT} release_upgrade": answered({"ok": True}),
    }
    with browser.window(PHONE) as page, stand_in(page, answers):
        page.goto(f"{browser.base}{RELEASES_PAGE}")
        page.click("text=Upgrade…")
        answers[f"{LUCI_ORBYT} releases"] = answered(state | {"upgrading": True})
        page.click("text=Upgrade and reboot")
        page.wait_for_selector(REBOOTING)
        # The upgrade ends, and the router is up.
        said = "orbyt-update: Image check failed."
        answers[f"{LUCI_ORBYT} releases"] = answered(state | {"log": [said]})
        page.wait_for_selector(STAYED)
        assert "did not reboot" in page.inner_text(STAYED)
        assert page.evaluate(CUT_BUTTONS) == []
        assert not page.is_visible(REBOOTING)
        page.wait_for_selector(".page-log[open]")
        assert said in page.inner_text(".page-log")


@spec(CAPABILITY, "A reboot followed", "A router busy, then back")
def test_a_page_loads_again_once_the_router_is_back(browser: Session) -> None:
    answers = {f"{LUCI_ORBYT} slot_switch": answered({"ok": True})}
    with browser.window(PHONE) as page, stand_in(page, answers):
        page.goto(f"{browser.base}{SLOTS_PAGE}")
        page.click("text=Switch to slot")
        page.click("text=Switch and reboot")
        page.wait_for_selector(REBOOTING)
        # A router that writes a slot is late with its answers.
        answers[f"{LUCI_ORBYT} slots"] = TIMED_OUT
        for _ in range(LATE_ANSWERS):
            with page.expect_response(UBUS):
                pass
        assert page.is_visible(REBOOTING)
        # The page's session went with the router's memory.
        with page.expect_event("load"):
            answers |= {
                "session access": NO_SESSION,
                f"{LUCI_ORBYT} slots": NO_SESSION,
            }


@spec(
    CAPABILITY,
    "Foreign names shown as text",
    "A command line that reads as another process",
)
def test_a_command_line_stays_in_its_column(router: Router) -> None:
    router.detach(FORGER)
    shown = until(
        lambda: [
            process
            for process in cast(
                "list[dict[str, str]]",
                page_answer(router, "luci", "getProcessList")["result"],
            )
            if process["COMMAND"].endswith(FORGED)
        ],
        timeout=ASKED_TIMEOUT,
        what="the process on the page's list",
    )
    assert [(process["USER"], process["COMMAND"].split()[0]) for process in shown] == [
        ("root", "sh")
    ]


@spec(CAPABILITY, "Foreign names shown as text", "A name with markup")
def test_a_name_with_markup_is_shown_as_text(browser: Session) -> None:
    loaded: list[str] = []
    with browser.window(DESKTOP) as page, stand_in(page, HOST_NAMED):
        page.on("request", lambda request: loaded.append(request.url))
        page.route(TRAFFIC, lambda route: route.fulfill(json=TRAFFIC_RECORDS))
        for path in (
            "admin/status/processes",
            "admin/status/overview",
            "admin/services/upnp",
            "admin/services/nlbw/display",
        ):
            browser.draw(page, path)
            if path.startswith("admin/services/nlbw"):
                page.hover(TRAFFIC_HOST)
            page.get_by_text(MARKUP).first.wait_for()
            assert page.locator(ELEMENT).count() == 0, path
            assert not any(url.endswith(IMAGE) for url in loaded), path
