"""The router's web pages in a browser (general-tests D5).

Playwright drives the test environment's Chromium by its path, without
Chromium's own sandbox, which refuses the namespace's root the tests run
as. A session logs in as LuCI's login page does, with the router's empty
password, and reads the menu as the pages do; a visit opens one page in
one window and says what went wrong in it.
"""

import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast, override

from playwright.sync_api import Error, sync_playwright

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from playwright.sync_api import BrowserContext, ConsoleMessage, Page

CHROMIUM = "chromium"
LUCI = "/cgi-bin/luci/"
MENU = f"{LUCI}admin/menu"
# The actions of a menu entry that draw a page: a view, a template, a
# form.
DRAWING = frozenset({"view", "template", "cbi", "form"})
# What a page has drawn: the view in #view without its spinner, or a
# template's content in #maincontent.
DRAWN = """() => {
    const view = document.querySelector('#view');
    if (view)
        return view.children.length > 0 && !view.querySelector('.spinning');
    const main = document.querySelector('#maincontent');
    return !!main && main.children.length > 0;
}"""
# How wide the page is drawn, and the window.
WIDTHS = "() => [document.documentElement.scrollWidth, window.innerWidth]"
WINDOW_HEIGHT = 800
DRAW_TIMEOUT_MS = 60_000


@dataclass(frozen=True, slots=True)
class Window:
    """A browser window: its width in pixels and its colour scheme."""

    width: int
    scheme: str

    @override
    def __str__(self) -> str:
        """Return the window as a test names it."""
        return f"{self.width} px, {self.scheme}"


# Each page's windows: a desktop's in light, a phone's in dark.
WINDOWS = (Window(1280, "light"), Window(375, "dark"))


def menu_pages(menu: Mapping[str, Any], path: tuple[str, ...] = ()) -> list[str]:
    """Return the paths of the pages ``menu`` offers, in its order.

    A page is an entry with no entries below it, a title and an action
    that draws it; an entry whose dependencies fail (``satisfied``
    false) is no page, nor anything below it.
    """
    if menu.get("satisfied") is False or (path and "title" not in menu):
        return []
    children = cast("dict[str, Mapping[str, Any]]", menu.get("children", {}))
    if not children:
        drawn = menu.get("action", {}).get("type") in DRAWING
        return ["/".join(path)] if drawn else []
    ordered = sorted(
        children.items(), key=lambda item: (item[1].get("order", 0), item[0])
    )
    return [
        page for name, child in ordered for page in menu_pages(child, (*path, name))
    ]


@dataclass(frozen=True, slots=True)
class Session:
    """A browser logged in to the router's web interface."""

    base: str
    context: BrowserContext
    page: Page

    def pages(self) -> list[str]:
        """Return the paths of the pages the session's menu offers."""
        menu = self.context.request.get(f"{self.base}{MENU}")
        return menu_pages(cast("Mapping[str, Any]", menu.json()))

    def visit(self, path: str, window: Window) -> list[str]:
        """Open the page at ``path`` in ``window``; say what went wrong.

        That is an uncaught error, an error logged, a page not drawn in
        time, or a page drawn wider than the window. A failed request is
        no error of the page's own: the status pages probe for tools
        that may be missing.
        """
        problems: list[str] = []

        def logged(message: ConsoleMessage) -> None:
            if message.type == "error" and not message.text.startswith(
                "Failed to load resource"
            ):
                problems.append(f"logged: {message.text}")

        def raised(error: Error) -> None:
            problems.append(f"raised: {error.message}")

        page = self.page
        page.set_viewport_size({"width": window.width, "height": WINDOW_HEIGHT})
        page.emulate_media(color_scheme=cast("Any", window.scheme))
        page.on("console", logged)
        page.on("pageerror", raised)
        try:
            page.goto(f"{self.base}{LUCI}{path}", wait_until="load")
            page.wait_for_function(DRAWN, timeout=DRAW_TIMEOUT_MS)
            drawn, inner = cast("list[int]", page.evaluate(WIDTHS))
            if drawn > inner:
                problems.append(f"drawn {drawn} px wide in a window of {inner}")
        except Error as error:
            problems.append(f"not drawn: {error.message.splitlines()[0]}")
        finally:
            page.remove_listener("console", logged)
            page.remove_listener("pageerror", raised)
        return problems


@contextmanager
def session(address: str) -> Generator[Session]:
    """Open a browser logged in to the web interface at ``address``.

    Close it on leaving.
    """
    executable = shutil.which(CHROMIUM)
    if executable is None:
        msg = f"no {CHROMIUM} on PATH: the test environment provides it"
        raise LookupError(msg)
    base = f"http://{address}"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=executable, args=["--no-sandbox"]
        )
        try:
            context = browser.new_context()
            answer = context.request.post(
                f"{base}{LUCI}",
                form={"luci_username": "root", "luci_password": ""},
                max_redirects=0,
            )
            if not any(
                cookie["name"] == "sysauth_http" for cookie in context.cookies()
            ):
                msg = f"LuCI's login was refused: {answer.status}"
                raise AssertionError(msg)
            yield Session(base, context, context.new_page())
        finally:
            browser.close()
