"""firmware/web-pages: the image's own pages in the web interface.

They come as LuCI apps, one for each software they drive and one for
Orbyt's own tools (luci-apps D1): each app's files, its catalogue, and
its backend's grants. The files and the catalogues are read from this
repository's feed and the grants and the backends' operations from the
router, called as LuCI's pages call them; every granted operation must
be called so by a test of this repository. How each page looks, its
order, its refresh and its confirmations, is verified in a browser
(verified-elsewhere); each page's own scenarios are in its capability's
module.
"""

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_EINAT, LUCI_ORBYT, LUCI_TAILSCALE, page_answer
from orbyt_tests.device.router import ACCESS_DENIED, NULL_SESSION
from orbyt_tests.model.repository import FEED_DIR, TESTS_DIR
from orbyt_tests.sandbox.oci import extract_root

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router

CAPABILITY = "firmware/web-pages"
LUCI_DIR = FEED_DIR / "luci"
# Where luci.mk installs an app's catalogue for Simplified Chinese, and
# where rpcd reads an access grant.
ROUTER_CATALOGUES = "/usr/lib/lua/luci/i18n"
GRANTS = "usr/share/rpcd/acl.d"
# Where LuCI reads its menu's entries, each package's in its own file.
MENU = "usr/share/luci/menu.d"
# What gives a page a style of its own: a stylesheet, a style element,
# a style attribute in markup or among E()'s attributes, a style set
# from a script.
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
# The test modules, one directory below the tests' root, and the call
# that reaches a backend as a page does.
TEST_MODULES = "*/test_*.py"
CALLED_AS_A_PAGE = "page_answer("


@dataclass(frozen=True, slots=True)
class App:
    """One of the image's LuCI apps, named after the software it drives.

    ``backend`` is its ubus object, ``reading`` the operation its first
    page reads, ``configurations`` the uci configurations its settings
    edit.
    """

    software: str
    backend: str
    reading: str
    configurations: frozenset[str]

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
    def catalogue(self) -> Path:
        """Return the app's Simplified Chinese catalogue."""
        return self.directory / "po" / "zh_Hans" / f"{self.software}.po"


APPS = (
    App("orbyt", LUCI_ORBYT, "slots", frozenset({"orbyt-ab", "orbyt-sync"})),
    App("tailscale", LUCI_TAILSCALE, "status", frozenset()),
    App("einat", LUCI_EINAT, "status", frozenset({"einat"})),
)
BY_SOFTWARE = pytest.mark.parametrize("app", APPS, ids=lambda app: app.software)


def _files(app: App) -> list[Path]:
    """Return the app's files but its catalogues."""
    return [
        path
        for path in app.directory.rglob("*")
        if path.is_file() and "po" not in path.relative_to(app.directory).parts
    ]


def _translatable(app: App) -> set[str]:
    """Return the strings the app's pages show: views' and menu's."""
    found: set[str] = set()
    for path in app.resources.rglob("*.js"):
        for single, double in TRANSLATED.findall(path.read_text(encoding="utf-8")):
            found.add(re.sub(r"\\(.)", r"\1", single or double))
    menu = json.loads(app.menu.read_text(encoding="utf-8"))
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


def _grant(app: App) -> dict[str, Any]:
    """Return the app's access grant, by its group."""
    return json.loads(app.grant.read_text(encoding="utf-8"))


def _operations(router: Router, app: App) -> set[str]:
    """Return the app's backend's operations, as ubus lists them."""
    return set(OPERATION.findall(router.run(f"ubus -v list {app.backend}")))


def _granted(app: App) -> set[str]:
    """Return the operations of the app's backend its grant names."""
    grants = _grant(app)[app.package]
    return {
        operation
        for kind in ("read", "write")
        for operation in grants[kind].get("ubus", {}).get(app.backend, [])
    }


def _calling(app: App) -> list[str]:
    """Return the test modules calling the app's backend as a page does.

    A module names the backend by its constant, LUCI_<SOFTWARE>.
    """
    constant = app.backend.upper().replace(".", "_")
    texts = (path.read_text(encoding="utf-8") for path in TESTS_DIR.glob(TEST_MODULES))
    return [text for text in texts if CALLED_AS_A_PAGE in text and constant in text]


@spec(CAPABILITY, "One LuCI app for each software", "The apps in the feed")
@BY_SOFTWARE
def test_each_app_is_its_software_s_own(app: App) -> None:
    # The feed's apps are these, each in LuCI's own layout, every part
    # named after its software.
    assert {path.name for path in LUCI_DIR.glob("luci-app-*")} == {
        other.package for other in APPS
    }
    named = [
        app.menu,
        app.grant,
        app.directory / "root/usr/share/rpcd/ucode" / app.backend,
        app.directory / "po" / "templates" / f"{app.software}.pot",
        app.catalogue,
    ]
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
    } == {app.backend}
    # Nothing of another app: its module, its backend, its grant.
    others = [other for other in APPS if other != app]
    found = {
        str(path.relative_to(app.directory)): name
        for path in _files(app)
        for other in others
        for name in (other.backend, other.package, f"'require {other.software}.")
        if name in path.read_text(encoding="utf-8")
    }
    assert found == {}


@spec(CAPABILITY, "LuCI's widgets alone", "The pages' files")
@BY_SOFTWARE
def test_the_pages_bring_no_style_of_their_own(app: App) -> None:
    files = _files(app)
    assert files
    assert [path.name for path in files if path.suffix == ".css"] == []
    found = {
        str(path.relative_to(app.directory)): match.group(0)
        for path in files
        for pattern in STYLES
        if (match := pattern.search(path.read_text(encoding="utf-8")))
    }
    assert found == {}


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
@BY_SOFTWARE
def test_every_string_of_the_pages_is_translated(router: Router, app: App) -> None:
    strings = _translatable(app)
    translations = _translations(app.catalogue)
    assert strings
    assert sorted(strings - translations.keys()) == []
    assert sorted(text for text in strings if not translations[text].strip()) == []
    # A translation of a string no page shows any longer is stale; the
    # grant's description is LuCI's scanner's too.
    description = str(_grant(app)[app.package]["description"])
    assert sorted(translations.keys() - strings - {description}) == []
    catalogue = f"{ROUTER_CATALOGUES}/{app.software}.zh-cn.lmo"
    assert router.returncode(f"test -s {catalogue}") == 0


@spec(CAPABILITY, "Fixed operations for a logged-in administrator", "Without a session")
@BY_SOFTWARE
def test_every_operation_is_refused_without_a_session(router: Router, app: App) -> None:
    operations = _operations(router, app)
    assert operations
    answers = {
        operation: router.ubus(NULL_SESSION, app.backend, operation)[0]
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
    granted: set[str] = set()
    for kind in ("read", "write"):
        assert set(grants[kind]) <= {"ubus", "uci"}, grants[kind]
        assert set(grants[kind].get("ubus", {})) <= {app.backend}, grants[kind]
        assert set(grants[kind].get("uci", [])) == app.configurations, grants[kind]
        granted |= set(grants[kind].get("ubus", {}).get(app.backend, []))
    assert granted == _operations(router, app)
    # A logged-in administrator's page is answered.
    answer = page_answer(router, app.backend, app.reading)
    assert answer
    assert answer.get("error") is None, answer


@spec(CAPABILITY, "Every operation of the pages tested", "An operation no test calls")
@BY_SOFTWARE
def test_every_operation_of_the_pages_has_a_test(app: App) -> None:
    granted = _granted(app)
    assert granted
    # The operation's name as a string, not a call: a test may loop
    # over operations.
    modules = _calling(app)
    assert [
        operation
        for operation in sorted(granted)
        if not any(f'"{operation}"' in text for text in modules)
    ] == []
