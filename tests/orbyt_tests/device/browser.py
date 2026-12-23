"""The router's web pages in a browser (general-tests D5).

Playwright drives the test environment's Chromium by its path, without
Chromium's own sandbox, which refuses the namespace's root the tests run
as. A session logs in as LuCI's login page does, with the router's empty
password, and reads the menu as the pages do; a test drives a page in a
window of its own, or visits one, which says what went wrong in it.
"""

import os
import shutil
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast, override

from playwright.sync_api import Error, sync_playwright

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from playwright.sync_api import BrowserContext, ConsoleMessage, Page

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject

CHROMIUM = "chromium"
# The driver's log of the browser's own output, in its environment.
DEBUG = "DEBUG"
BROWSER_OUTPUT = "pw:browser"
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
DRAW_TIMEOUT_MS = 90_000
# LuCI gives each call a page makes to the router 20 s (rpc.js), the
# board's measure. The emulated router answers an order slower: the
# startup page's list of the init scripts outlasted it on the R4S. Here
# a call gets as long as the page's draw, set on LuCI's object as the
# page makes it.
LONGER_CALLS = f"""(() => {{
    let luci;
    Object.defineProperty(window, 'L', {{
        configurable: true,
        get: () => luci,
        set: (value) => {{
            value.env.rpctimeout = {DRAW_TIMEOUT_MS // 1000};
            luci = value;
        }},
    }});
}})();"""
# uhttpd gives a call 60 s, and a call in a batch of calls, as a page
# sends those it makes at once, what is left of 30 s after the batch's
# answer before: it closes the connection then, which the page takes for
# a request its browser aborted (general-tests D5). The emulated router
# outlasted both with the startup page's list of the init scripts. Here
# both are as long as the page's draw, for the router's web server.
SERVER_LIMITS = ("script_timeout", "network_timeout")
RESTART_SERVER = "/etc/init.d/uhttpd restart"
# How long the restarted web server has to answer again.
SERVER_TIMEOUT = 30.0


def _restart_server(router: Router, settings: str) -> None:
    """Apply ``settings`` to the web server, restart it, await it."""

    def answers() -> bool:
        try:
            router.http("/", timeout=5)
        except OSError:
            return False
        return True

    router.run(f"{settings} && {RESTART_SERVER}")
    until(answers, timeout=SERVER_TIMEOUT, what="the restarted web server")


@contextmanager
def longer_server_calls(router: Router) -> Generator[None]:
    """Give the router's web server the page's draw limit for a call.

    Inside the block, as ``SERVER_LIMITS`` says. The settings are never
    committed, and are reverted on leaving.
    """
    limit = DRAW_TIMEOUT_MS // 1000
    settings = [f"uci set uhttpd.main.{name}={limit}" for name in SERVER_LIMITS]
    _restart_server(router, " && ".join(settings))
    try:
        yield
    finally:
        _restart_server(router, "uci revert uhttpd")


@dataclass(frozen=True, slots=True)
class Window:
    """A browser window: its width in pixels and its colour scheme."""

    width: int
    scheme: Literal["light", "dark"]

    @override
    def __str__(self) -> str:
        """Return the window as a test names it."""
        return f"{self.width} px, {self.scheme}"


DESKTOP = Window(1280, "light")
PHONE = Window(375, "dark")
# The windows each page is visited in.
WINDOWS = (DESKTOP, PHONE)


def menu_pages(menu: JSONObject, path: tuple[str, ...] = ()) -> list[str]:
    """Return the paths of the pages ``menu`` offers, in its order.

    A page is an entry with no entries below it, a title and an action
    that draws it; an entry whose dependencies fail (``satisfied``
    false) is no page, nor anything below it.
    """
    if menu.get("satisfied") is False or (path and "title" not in menu):
        return []
    children = cast("dict[str, JSONObject]", menu.get("children", {}))
    if not children:
        drawn = menu.get("action", {}).get("type") in DRAWING
        return ["/".join(path)] if drawn else []
    ordered = sorted(
        children.items(), key=lambda item: (item[1].get("order", 0), item[0])
    )
    return [
        page for name, child in ordered for page in menu_pages(child, (*path, name))
    ]


@dataclass(slots=True)
class Session:
    """A browser logged in to the router's web interface.

    ``start`` launches a browser and logs it in. Each window is a page
    of its own, so that one page's end is no other's, and a browser that
    has gone is started again for the next one.
    """

    base: str
    start: Callable[[], BrowserContext]
    context: BrowserContext

    def pages(self) -> list[str]:
        """Return the paths of the pages the session's menu offers."""
        menu = self.context.request.get(f"{self.base}{MENU}")
        return menu_pages(cast("JSONObject", menu.json()))

    @contextmanager
    def window(self, window: Window) -> Generator[Page]:
        """Open an empty page in ``window``, closed on leaving.

        Whatever a test waits for in it gets the time a page's drawing
        does, as the menu and a page opened from it take as long.
        """
        if not self.context.browser or not self.context.browser.is_connected():
            self.context = self.start()
        page = self.context.new_page()
        page.set_viewport_size({"width": window.width, "height": WINDOW_HEIGHT})
        page.emulate_media(color_scheme=window.scheme)
        page.set_default_timeout(DRAW_TIMEOUT_MS)
        try:
            yield page
        finally:
            if not page.is_closed():
                page.close()

    def draw(self, page: Page, path: str) -> None:
        """Load the page at ``path`` in ``page``; wait until drawn."""
        page.goto(f"{self.base}{LUCI}{path}", wait_until="load")
        page.wait_for_function(DRAWN)

    def visit(self, path: str, window: Window) -> list[str]:
        """Open the page at ``path`` in ``window``; say what went wrong.

        That is an uncaught error, an error logged, a page that crashed
        or was not drawn in time, or a page drawn wider than the window.
        A failed request is no error of the page's own: the status pages
        probe for tools that may be missing.
        """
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

        with self.window(window) as page:
            page.on("console", logged)
            page.on("pageerror", raised)
            page.on("crash", crashed)
            try:
                self.draw(page, path)
                drawn, inner = cast("list[int]", page.evaluate(WIDTHS))
                if drawn > inner:
                    problems.append(f"drawn {drawn} px wide in a window of {inner}")
            except Error as error:
                problems.append(f"not drawn: {error.message.splitlines()[0]}")
        return problems


@contextmanager
def _browser_output() -> Generator[None]:
    """Have the Playwright driver started within log the browser."""
    before = os.environ.get(DEBUG)
    os.environ[DEBUG] = BROWSER_OUTPUT
    try:
        yield
    finally:
        if before is None:
            del os.environ[DEBUG]
        else:
            os.environ[DEBUG] = before


@contextmanager
def session(address: str) -> Generator[Session]:
    """Open a browser logged in to the web interface at ``address``.

    Close it on leaving. The browser's own output goes to the test's
    (``DEBUG=pw:browser``), where a failed visit shows why the browser
    ended, if it did.
    """
    executable = shutil.which(CHROMIUM)
    if executable is None:
        msg = f"no {CHROMIUM} on PATH: the test environment provides it"
        raise LookupError(msg)
    base = f"http://{address}"
    with ExitStack() as stack:
        stack.enter_context(_browser_output())
        playwright = stack.enter_context(sync_playwright())

        def start() -> BrowserContext:
            browser = playwright.chromium.launch(
                executable_path=executable, args=["--no-sandbox"]
            )
            stack.callback(browser.close)
            context = browser.new_context()
            context.add_init_script(LONGER_CALLS)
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
            return context

        yield Session(base, start, start())
