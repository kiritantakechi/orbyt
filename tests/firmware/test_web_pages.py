"""firmware/web-pages: the image's own pages in the web interface.

Their files, their catalogue, and their backend's grants. The files and
the catalogue are read from this repository's feed and the grants and
the backend's operations from the router, called as LuCI's pages call
them. How each page looks, its order, its refresh and its confirmations,
is verified in a browser (verified-elsewhere); each page's own scenarios
are in its capability's module.
"""

import json
import re
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.pages import BACKEND, page_answer
from orbyt_tests.device.router import ACCESS_DENIED, NULL_SESSION
from orbyt_tests.model.repository import FEED_DIR

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router

CAPABILITY = "firmware/web-pages"
PAGES_DIR = FEED_DIR / "luci" / "luci-app-orbyt-pages"
RESOURCES = PAGES_DIR / "htdocs" / "luci-static" / "resources"
MENU = PAGES_DIR / "root/usr/share/luci/menu.d/luci-app-orbyt-pages.json"
CATALOGUE = PAGES_DIR / "po" / "zh_Hans" / "orbyt-pages.po"
# The catalogue as luci.mk installs it, and the pages' grants.
ROUTER_CATALOGUE = "/usr/lib/lua/luci/i18n/orbyt-pages.zh-cn.lmo"
ACL = "/usr/share/rpcd/acl.d/luci-app-orbyt-pages.json"
GROUP = "luci-app-orbyt-pages"
# The configurations of the pages' services, which their settings edit.
CONFIGURATIONS = {"orbyt-ab", "orbyt-sync", "einat"}
# What gives a page a style of its own: a stylesheet, a style element,
# a style attribute in markup or among E()'s attributes, a style set
# from a script.
STYLES = (
    re.compile(r"<style\b|\bstylesheet\b", re.IGNORECASE),
    re.compile(r"\bstyle\s*=|['\"]?\bstyle['\"]?\s*:"),
    re.compile(r"\.style\b|\bcssText\b"),
)
# A string a view or the shared module translates: _('...') or _("...").
TRANSLATED = re.compile(r"""\b_\(\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")""")
# An operation of the backend in ubus's verbose list: its name and
# arguments, one to a line.
OPERATION = re.compile(r'^\s+"(\w+)":\{', re.MULTILINE)


def _translatable() -> set[str]:
    """Return the strings the pages show: the views' and the menu's."""
    found: set[str] = set()
    for path in RESOURCES.rglob("*.js"):
        for single, double in TRANSLATED.findall(path.read_text(encoding="utf-8")):
            found.add(re.sub(r"\\(.)", r"\1", single or double))
    menu = json.loads(MENU.read_text(encoding="utf-8"))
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


def _acl_description() -> str:
    """Return the description of the pages' grant.

    LuCI's scanner takes it into the catalogue.
    """
    acl = PAGES_DIR / "root" / ACL.lstrip("/")
    return str(json.loads(acl.read_text(encoding="utf-8"))[GROUP]["description"])


def _operations(router: Router) -> set[str]:
    """Return the backend's operations, as ubus lists them."""
    return set(OPERATION.findall(router.run(f"ubus -v list {BACKEND}")))


@spec(CAPABILITY, "LuCI's widgets alone", "The pages' files")
def test_the_pages_bring_no_style_of_their_own() -> None:
    files = [
        path
        for path in PAGES_DIR.rglob("*")
        if path.is_file() and "po" not in path.relative_to(PAGES_DIR).parts
    ]
    assert files
    assert [path.name for path in files if path.suffix == ".css"] == []
    found = {
        str(path.relative_to(PAGES_DIR)): match.group(0)
        for path in files
        for pattern in STYLES
        if (match := pattern.search(path.read_text(encoding="utf-8")))
    }
    assert found == {}


@spec(CAPABILITY, "Simplified Chinese", "Every string translated")
def test_every_string_of_the_pages_is_translated(router: Router) -> None:
    strings = _translatable()
    translations = _translations(CATALOGUE)
    assert strings
    assert sorted(strings - translations.keys()) == []
    assert sorted(text for text in strings if not translations[text].strip()) == []
    # A translation of a string no page shows any longer is stale.
    assert sorted(translations.keys() - strings - {_acl_description()}) == []
    assert router.returncode(f"test -s {ROUTER_CATALOGUE}") == 0


@spec(CAPABILITY, "Fixed operations for a logged-in administrator", "Without a session")
def test_every_operation_is_refused_without_a_session(router: Router) -> None:
    operations = _operations(router)
    assert operations
    answers = {
        operation: router.ubus(NULL_SESSION, BACKEND, operation)[0]
        for operation in sorted(operations)
    }
    assert {
        operation: status
        for operation, status in answers.items()
        if status != ACCESS_DENIED
    } == {}


@spec(CAPABILITY, "Fixed operations for a logged-in administrator", "The grants")
def test_the_grants_name_the_operations_and_the_configurations(
    router: Router,
) -> None:
    acl = json.loads(router.run(f"cat {ACL}"))
    assert set(acl) == {GROUP}
    grants = acl[GROUP]
    granted: set[str] = set()
    for kind in ("read", "write"):
        assert set(grants[kind]) <= {"ubus", "uci"}, grants[kind]
        assert set(grants[kind]["ubus"]) == {BACKEND}, grants[kind]
        assert set(grants[kind]["uci"]) == CONFIGURATIONS, grants[kind]
        granted |= set(grants[kind]["ubus"][BACKEND])
    assert granted == _operations(router)
    # A logged-in administrator's page is answered.
    assert page_answer(router, "slots")["slot"] in {"a", "b"}
