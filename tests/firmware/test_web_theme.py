"""firmware/web-theme: the image's own LuCI theme.

Its default, its coverage and its sources.

The coverage, LuCI's icons and the pages are read as the router serves
them, LuCI's stock theme beside the image's own; the theme's files are
read from this repository's feed. The menu, the drawer and the switch
between light and dark are used in a browser, and every page of the menu
is opened in one, at a desktop's width and at a phone's; how the icons
and the graphs look is verified by eye (verified-elsewhere).
"""

import json
import re
import tomllib
from http import HTTPStatus
from http.client import HTTPConnection
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlencode

import pytest

from orbyt_tests import spec
from orbyt_tests.device.browser import (
    DESKTOP,
    DRAW_TIMEOUT,
    PHONE,
    WINDOWS,
    Window,
    session,
)
from orbyt_tests.device.pages import longer_server_calls
from orbyt_tests.model.repository import FEED_DIR

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Page

    from orbyt_tests.device.browser import Session
    from orbyt_tests.device.router import Router

CAPABILITY = "firmware/web-theme"
THEME_DIR = FEED_DIR / "luci" / "luci-theme-corona"
EXCEPTIONS = Path(__file__).with_name("web-theme-exceptions.toml")
THEME = "/luci-static/corona"
STOCK = "/luci-static/bootstrap"
# What loads a resource, in markup, in a stylesheet and in a script,
# when it names another host: a scheme's // or a scheme-relative //.
# Links (<a href>) load nothing.
LOADS = (
    re.compile(
        r"<(?:link|script|img|source|iframe|object|embed)\b[^>]*\b(?:href|src)"
        r"\s*=\s*[\"']?\s*(?:[a-z]+:)?//",
        re.IGNORECASE,
    ),
    re.compile(r"url\(\s*[\"']?\s*(?:[a-z]+:)?//", re.IGNORECASE),
    re.compile(r"@import\s+(?:url\()?\s*[\"']?\s*(?:[a-z]+:)?//", re.IGNORECASE),
    re.compile(r"\b(?:fetch|import)\s*\(\s*[\"'`](?:[a-z]+:)?//", re.IGNORECASE),
)
SOURCES = (".ut", ".css", ".js", ".svg")
# The icons LuCI's pages draw, under its resources: luci-base's devices,
# ports, signal strength and loading, and the file browser's.
LUCI_ICONS = "cd /www/luci-static/resources && ls icons/*.svg cbi/*.svg"
GENERIC_GLYPH = "icons/generic.svg"
LUCI = "/cgi-bin/luci/"
OVERVIEW = "admin/status/overview"
SLOTS = "admin/system/orbyt-slots"
# The mark is an inline <svg class="orbyt-mark">; the pages name the
# theme's own icon file as their icon.
MARK = 'class="orbyt-mark"'
ICON = re.compile(
    rf"<link\b[^>]*\brel=[\"']icon[\"'][^>]*\bhref=[\"']{re.escape(THEME)}/mark\.svg[\"']",
    re.IGNORECASE,
)
# The sidebar's parts: the filter, the entries it shows, a group and its
# title, whose click folds it.
FILTER = "#menu-filter"
MENU_ENTRY = "#mainmenu a"
SHOWN = f"{MENU_ENTRY}:visible"
GROUP = '#mainmenu details[data-group="{}"]'
# The modes LuCI's modules and the browser's own widgets read.
MODES = """() => [
    document.documentElement.dataset.darkmode,
    getComputedStyle(document.documentElement).colorScheme,
]"""
DARK = ["true", "dark"]
LIGHT = ["false", "light"]
# The overview's cards, its sections that show, each as [top, bottom,
# left, right] in whole pixels, after the page's own box. They are drawn
# at once, so the storage's meters stand for all.
STORAGE = '[data-include="storage"]'
METER = f"{STORAGE} .cbi-progressbar"
CARDS = """() => [...document.querySelectorAll("#view, #view > .cbi-section")]
    .map((card) => card.getBoundingClientRect())
    .filter((box) => box.height)
    .map((box) => [box.top, box.bottom, box.left, box.right].map(Math.round))
"""
DATA_DISK = "/mnt/data"
# Pages of tables, whose rows every router has, and a window where the
# menu is a drawer and the tables are not stacked yet.
TABLES = (
    "admin/status/processes",
    "admin/status/routesj",
    "admin/network/firewall/rules",
)
TABLET = Window(800, "light")
# What a line's end cuts on a page: words in the tables' cells, but in a
# process's command, which LuCI breaks anywhere itself; and names that
# LuCI lists with their values (ui.itemlist()) from the value.
CUT = """() => {
    const cell = '.th, .td:not(:has([style*="word-break"]))';
    const range = document.createRange();
    const cut = [];
    const cells = document.createTreeWalker(
        document.querySelector("#view"),
        NodeFilter.SHOW_TEXT,
        (text) => text.parentElement.closest(cell)
            ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP,
    );
    while (cells.nextNode()) {
        const text = cells.currentNode;
        for (const { 0: word, index } of text.data.matchAll(/[^\\s/-]+/g)) {
            range.setStart(text, index);
            range.setEnd(text, index + word.length);
            // A word that starts a line has an empty box at the last one's end.
            const boxes = [...range.getClientRects()].filter((box) => box.width);
            if (new Set(boxes.map((box) => box.top)).size > 1)
                cut.push(word);
        }
    }
    for (const name of document.querySelectorAll("#view .nowrap > strong")) {
        range.selectNodeContents(name.parentElement);
        range.setStartAfter(name);
        const [value] = range.getClientRects();
        if (value?.top >= name.getBoundingClientRect().bottom)
            cut.push(name.parentElement.textContent);
    }
    return cut;
}"""
# Where the image's own apps (firmware/web-pages) declare their menu
# entries, in this repository's feed.
OWN_MENUS = "*/root/usr/share/luci/menu.d/*.json"


def _uncommented(css: str) -> str:
    """Return a stylesheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _classes(css: str) -> set[str]:
    """Return the class names in the selectors of a stylesheet.

    An attribute selector's value names no class, though it may hold a
    dot: ``[data-widget="CBI.Value"]``, ``[src$=".svg"]``.
    """
    text = _uncommented(css)
    selectors = (
        re.sub(r"\[[^\]]*\]", "", sel)
        for sel in re.findall(r"([^{}]+)\{", text)
        if not sel.lstrip().startswith("@")
    )
    return {
        name for sel in selectors for name in re.findall(r"\.(-?[_a-zA-Z][\w-]*)", sel)
    }


def _glyphs(css: str) -> dict[str, str]:
    """Return the icons a stylesheet gives a glyph, with its path.

    The icons are LuCI's, ``icons/<name>.svg``.
    """
    text = _uncommented(css)
    return {
        icon: glyph.group(1)
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text)
        if (glyph := re.search(r"--glyph:\s*url\(([^)]+)\)", body))
        for icon in re.findall(r'/resources/((?:icons|cbi)/[\w.-]+\.svg)"', selector)
    }


def _loads(text: str) -> list[str]:
    """Return the references in ``text`` that load from another host."""
    return [match.group(0) for pattern in LOADS for match in pattern.finditer(text)]


def _get(router: Router, path: str) -> str:
    status, body = router.http(path)
    assert status == HTTPStatus.OK, (path, status)
    return body


def _own_pages() -> set[str]:
    """Return the pages the image's own apps add to the menu."""
    return {
        page
        for menu in (FEED_DIR / "luci").glob(OWN_MENUS)
        for page in json.loads(menu.read_text(encoding="utf-8"))
    }


def _open(browser: Session, page: Page, path: str) -> None:
    """Load the page at ``path`` in ``page``, its menu drawn too."""
    browser.draw(page, path)
    page.wait_for_selector(MENU_ENTRY, state="attached")


def _entries(page: Page) -> list[str]:
    """Return the entries the sidebar shows, by their titles."""
    return page.locator(SHOWN).all_inner_texts()


def _login(router: Router) -> str:
    """Log in to LuCI as root and return the session cookie.

    The image has no password set.
    """
    connection = HTTPConnection(router.address, timeout=30)
    try:
        connection.request(
            "POST",
            LUCI,
            body=urlencode({"luci_username": "root", "luci_password": ""}),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        cookie = connection.getresponse().getheader("Set-Cookie")
    finally:
        connection.close()
    assert cookie is not None, "the login set no session cookie"
    return cookie.split(";", 1)[0]


@pytest.fixture
def browser(router: Router) -> Iterator[Session]:
    """Yield a browser logged in to the router's web interface.

    A session of its own, which keeps nothing of the one before.
    """
    with longer_server_calls(router, DRAW_TIMEOUT), session(router.address) as opened:
        yield opened


@spec(CAPABILITY, "The image's own theme on a fresh install", "Fresh install")
def test_a_fresh_install_uses_the_theme(router: Router) -> None:
    assert router.run("uci get luci.main.mediaurlbase") == THEME
    _, page = router.http("/cgi-bin/luci/")
    assert f"{THEME}/cascade.css" in page, page[:400]


@spec(
    CAPABILITY,
    "The image's own theme on a fresh install",
    "An administrator's choice across an upgrade",
)
def test_an_administrators_theme_survives_an_upgrade(
    router: Router, upgrade_image: Path
) -> None:
    router.run(f"uci set luci.main.mediaurlbase={STOCK} && uci commit luci")
    router.upgrade(upgrade_image)
    assert router.run("uci get luci.main.mediaurlbase") == STOCK


@spec(CAPABILITY, "A menu to find a page in", "A page found by its name")
def test_the_menu_finds_a_page_by_its_name(browser: Session) -> None:
    with browser.window(DESKTOP) as page:
        _open(browser, page, OVERVIEW)
        page.fill(FILTER, "slots")
        assert _entries(page) == ["Boot slots"]
        # A group's own name shows its pages, each of them.
        page.fill(FILTER, "vpn")
        assert "Tailscale" in _entries(page)
        page.fill(FILTER, "slots")
        page.press(FILTER, "Enter")
        page.wait_for_url(f"**/{SLOTS}")


@spec(CAPABILITY, "A menu to find a page in", "A group left open")
def test_the_menu_keeps_a_group_the_reader_opened(browser: Session) -> None:
    system, network = (GROUP.format(name) for name in ("system", "network"))
    with browser.window(DESKTOP) as page:
        _open(browser, page, SLOTS)
        # The page's own group is open, the others closed at first.
        page.wait_for_selector(f"{system}[open]")
        page.click(f"{network}:not([open]) > summary")
        page.wait_for_selector(f"{network}[open]")
        _open(browser, page, OVERVIEW)
        page.wait_for_selector(f"{network}[open]")
        page.wait_for_selector(f"{system}:not([open])")


@spec(CAPABILITY, "Light and dark", "A browser that prefers dark")
def test_a_browser_that_prefers_dark_gets_dark_pages(browser: Session) -> None:
    for window, modes in ((DESKTOP, LIGHT), (PHONE, DARK)):
        with browser.window(window) as page:
            _open(browser, page, OVERVIEW)
            assert page.evaluate(MODES) == modes, window


@spec(CAPABILITY, "Light and dark", "Dark pinned in a light browser")
def test_dark_pinned_in_a_light_browser_stays(browser: Session) -> None:
    with browser.window(DESKTOP) as page:
        _open(browser, page, OVERVIEW)
        page.click("#theme-switch [data-choice=dark]")
        assert page.evaluate(MODES) == DARK
    with browser.window(DESKTOP) as page:
        _open(browser, page, SLOTS)
        assert page.evaluate(MODES) == DARK


@spec(CAPABILITY, "The overview in rows of cards", "Cards side by side")
def test_the_overview_is_rows_of_cards(browser: Session) -> None:
    for window in WINDOWS:
        with browser.window(window) as page:
            _open(browser, page, OVERVIEW)
            page.wait_for_selector(METER)
            (_, _, *edges), *cards = page.evaluate(CARDS)
        rows = {top: [card for card in cards if card[0] == top] for top, *_ in cards}
        for row in rows.values():
            assert len({bottom for _, bottom, *_ in row}) == 1, (str(window), row)
            assert [row[0][2], row[-1][3]] == edges, (str(window), row)
        assert max(map(len, rows.values())) == (2 if window == DESKTOP else 1)


@spec(CAPABILITY, "The overview in rows of cards", "The disks alone")
def test_the_overview_lists_the_disks_alone(router: Router, browser: Session) -> None:
    mounts = [line.split() for line in router.run("cat /proc/mounts").splitlines()]
    with browser.window(DESKTOP) as page:
        _open(browser, page, OVERVIEW)
        page.wait_for_selector(METER)
        meters = page.locator(f"{STORAGE} .td:first-child").all_inner_texts()
    assert meters == [
        "Disk space",
        "Temp space",
        *(f"{device} ({path})" for device, path, *_ in mounts if path == DATA_DISK),
    ]


@spec(CAPABILITY, "Words and pairs whole", "Lines broken between words")
def test_no_line_cuts_a_word_or_a_pair(browser: Session) -> None:
    for window in (DESKTOP, TABLET):
        with browser.window(window) as page:
            for path in (OVERVIEW, *TABLES):
                _open(browser, page, path)
                page.wait_for_selector("#view .td")
                assert page.evaluate(CUT) == [], (path, str(window))


@spec(CAPABILITY, "Usable at phone width", "A page at phone width")
def test_the_menu_is_a_drawer_on_a_phone(browser: Session) -> None:
    with browser.window(PHONE) as page:
        _open(browser, page, OVERVIEW)
        assert _entries(page) == []
        page.click("#menu-toggle")
        page.wait_for_selector(FILTER)
        assert "Overview" in _entries(page)
        page.keyboard.press("Escape")
        page.wait_for_selector(FILTER, state="hidden")
    assert browser.visit(OVERVIEW, PHONE) == []


@spec(CAPABILITY, "Every widget styled", "Compare with the stock theme")
def test_every_class_of_the_stock_theme_is_styled(router: Router) -> None:
    stock = _classes(_get(router, f"{STOCK}/cascade.css"))
    ours = _classes(_get(router, f"{THEME}/cascade.css"))
    entries = tomllib.loads(EXCEPTIONS.read_text(encoding="utf-8"))["class"]
    reviewed = {entry["class"]: entry["reason"] for entry in entries}
    assert all(reason.strip() for reason in reviewed.values())
    assert sorted(stock - ours - reviewed.keys()) == []
    # An entry is stale once the theme styles its class, or the stock
    # theme no longer does.
    assert sorted(name for name in reviewed if name in ours or name not in stock) == []


@spec(
    CAPABILITY,
    "LuCI's icons and colors in the theme's style",
    "Every icon has its glyph",
)
def test_every_icon_of_luci_has_a_glyph(router: Router) -> None:
    shipped = set(router.run(LUCI_ICONS).split())
    glyphs = _glyphs(_get(router, f"{THEME}/cascade.css"))
    assert shipped
    assert sorted(shipped - glyphs.keys()) == []
    # A glyph is stale once LuCI no longer ships its icon.
    assert sorted(glyphs.keys() - shipped) == []
    glyph_paths = {*glyphs.values(), GENERIC_GLYPH}
    unserved = [
        path
        for path in glyph_paths
        if router.http(f"{THEME}/{path}")[0] != HTTPStatus.OK
    ]
    assert sorted(unserved) == []


@spec(CAPABILITY, "Nothing from outside the router", "The login page")
def test_the_login_page_loads_nothing_from_outside(router: Router) -> None:
    _, page = router.http("/cgi-bin/luci/")
    assert f"{THEME}/" in page
    assert _loads(page) == []
    assert _loads(_get(router, f"{THEME}/cascade.css")) == []


@spec(CAPABILITY, "Nothing from outside the router", "The theme's files")
def test_the_theme_files_load_nothing_from_outside() -> None:
    files = [path for path in THEME_DIR.rglob("*") if path.suffix in SOURCES]
    assert files
    found = {
        str(path.relative_to(THEME_DIR)): loads
        for path in files
        if (loads := _loads(path.read_text(encoding="utf-8")))
    }
    assert found == {}


@spec(CAPABILITY, "Orbyt's mark", "The mark on the pages")
def test_the_login_and_the_pages_carry_the_mark(router: Router) -> None:
    _, login = router.http(LUCI)
    status, page = router.http(f"{LUCI}{OVERVIEW}", headers={"Cookie": _login(router)})
    assert status == HTTPStatus.OK, status
    pages = {"the login page": login, "a page after login": page}
    assert [name for name, text in pages.items() if MARK not in text] == []
    assert [name for name, text in pages.items() if not ICON.search(text)] == []
    assert "<svg" in _get(router, f"{THEME}/mark.svg")


@spec(
    CAPABILITY,
    "Every page of the menu drawn in a browser",
    "Every page of the menu in a browser",
)
def test_every_page_of_the_menu_draws(
    browser: Session, subtests: pytest.Subtests
) -> None:
    pages = browser.pages()
    assert _own_pages() <= set(pages)
    for page in pages:
        for window in WINDOWS:
            with subtests.test(page=page, window=str(window)):
                assert browser.visit(page, window) == []
