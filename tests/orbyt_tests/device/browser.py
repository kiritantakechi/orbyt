"""Headless Chromium driver for router LuCI web interface tests.

Drives Chromium via Playwright with ``--no-sandbox`` inside the rootless
test user namespace. ``Session`` authenticates against LuCI with the
default empty ``root`` password, enumerates menu views, and checks
rendered pages for uncaught errors, console errors, horizontal overflow,
and clipped action buttons.
"""

import os
import re
import shutil
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast, override

from playwright.sync_api import Error, sync_playwright

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping

    from playwright.sync_api import BrowserContext, ConsoleMessage, Page, Route

    from orbyt_tests.model.data import JSONObject

CHROMIUM = "chromium"
# Environment variable enabling Playwright browser stderr forwarding.
DEBUG = "DEBUG"
BROWSER_OUTPUT = "pw:browser"
LUCI = "/cgi-bin/luci/"
MENU = f"{LUCI}admin/menu"
# JSON-RPC ubus endpoint (single call or batched array).
UBUS = re.compile(r"/ubus/")
# ubus JSON-RPC payloads for an rpcd 30 s call timeout and an unknown
# session (such as a pre-reboot session token).
TIMED_OUT: Mapping[str, object] = frozendict({"result": (7,)})
NO_SESSION: Mapping[str, object] = frozendict(
    {"error": frozendict({"code": -32002, "message": "Access denied"})}
)
# Menu action types that render a page in the browser.
DRAWING = frozenset({"view", "template", "cbi", "form"})
# Predicate satisfied once a LuCI view (#view without .spinning) or
# server-rendered template (#maincontent) finishes rendering.
DRAWN = """() => {
    const view = document.querySelector('#view');
    if (view)
        return view.children.length > 0 && !view.querySelector('.spinning');
    const main = document.querySelector('#maincontent');
    return !!main && main.children.length > 0;
}"""
# Document scroll width paired with viewport width.
WIDTHS = "() => [document.documentElement.scrollWidth, window.innerWidth]"
# Visible buttons protruding past their enclosing card (excluding
# horizontally scrollable containers) or clipped in .cbi-page-actions.
CUT_BUTTONS = """() => {
    const cards = '.alert-message, .cbi-section, .modal, .page-card';
    const shown = (button) => button.offsetParent && button.clientWidth;
    const scrolls = (element) => getComputedStyle(element).overflowX !== 'visible';
    const reached = (button, card) => {
        for (let at = button.parentElement; card.contains(at); at = at.parentElement)
            if (scrolls(at))
                return true;
        return false;
    };
    const outside = (button) => {
        const card = button.closest(cards);
        if (!card || reached(button, card))
            return false;
        const inner = button.getBoundingClientRect();
        const outer = card.getBoundingClientRect();
        return inner.left < outer.left - 1 || inner.right > outer.right + 1;
    };
    const cut = (button) => button.scrollWidth > button.clientWidth;
    const all = (selector) => [...document.querySelectorAll(selector)].filter(shown);
    return [
        ...all('button, .btn, .cbi-button').filter(outside),
        ...all('.cbi-page-actions :is(.cbi-button, li)').filter(cut),
    ].map((button) => button.innerText);
}"""
WINDOW_HEIGHT = 800
# Maximum page render time in seconds under software emulation.
DRAW_TIMEOUT = 90
# Override LuCI's 20 s hardware RPC timeout (rpc.js) to match
# DRAW_TIMEOUT for slower TCG-emulated ubus calls.
LONGER_CALLS = f"""(() => {{
    let luci;
    Object.defineProperty(window, 'L', {{
        configurable: true,
        get: () => luci,
        set: (value) => {{
            value.env.rpctimeout = {DRAW_TIMEOUT};
            luci = value;
        }},
    }});
}})();"""


@dataclass(frozen=True, slots=True)
class Window:
    """Browser viewport width in pixels and preferred color scheme."""

    width: int
    scheme: Literal["light", "dark"]

    @override
    def __str__(self) -> str:
        """Format viewport dimensions and color scheme for test IDs."""
        return f"{self.width} px, {self.scheme}"


DESKTOP = Window(1280, "light")
PHONE = Window(375, "dark")
# Standard desktop and mobile viewports exercised across all pages.
WINDOWS = (DESKTOP, PHONE)


def menu_pages(menu: JSONObject, path: tuple[str, ...] = ()) -> list[str]:
    """Return renderable leaf paths from LuCI ``menu`` in sort order.

    Includes titled leaf entries whose dependencies are satisfied and
    whose action renders a view, template, or form.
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


def answered(data: Mapping[str, object]) -> Mapping[str, object]:
    """Return a successful ubus JSON-RPC result wrapping ``data``."""
    return frozendict({"result": (0, data)})


@contextmanager
def stand_in(
    page: Page, answers: Mapping[str, Mapping[str, object]]
) -> Generator[None]:
    """Intercept ubus calls on ``page`` matching keys in ``answers``.

    Keys take the form ``"<object> <method>"`` (such as
    ``"luci.orbyt slots"``) and are evaluated per request; unmatched
    calls pass through to the router.
    """

    def answer(route: Route) -> None:
        sent = cast("JSONObject | list[JSONObject]", route.request.post_data_json)
        replies = [
            route.fetch(post_data=call).json()
            if (said := answers.get(" ".join(call.get("params", ())[1:3]))) is None
            else {"jsonrpc": "2.0", "id": call["id"], **said}
            for call in (sent if isinstance(sent, list) else [sent])
        ]
        route.fulfill(json=replies if isinstance(sent, list) else replies[0])

    page.route(UBUS, answer)
    try:
        yield
    finally:
        page.unroute_all(behavior="ignoreErrors")


# Mutable: replaces context in place if the browser disconnects.
@dataclass(slots=True)
class Session:
    """Authenticated Chromium session against the router's LuCI UI."""

    base: str
    start: Callable[[], BrowserContext]
    context: BrowserContext

    def pages(self) -> list[str]:
        """Fetch LuCI's menu JSON and return renderable page paths."""
        menu = self.context.request.get(f"{self.base}{MENU}")
        return menu_pages(cast("JSONObject", menu.json()))

    @contextmanager
    def window(self, window: Window) -> Generator[Page]:
        """Open a page sized to ``window`` and close it on exit."""
        if not self.context.browser or not self.context.browser.is_connected():
            self.context = self.start()
        page = self.context.new_page()
        try:
            page.set_viewport_size({"width": window.width, "height": WINDOW_HEIGHT})
            page.emulate_media(color_scheme=window.scheme)
            page.set_default_timeout(DRAW_TIMEOUT * 1000)
            yield page
        finally:
            if not page.is_closed():
                page.close()

    def draw(self, page: Page, path: str) -> None:
        """Load LuCI ``path`` in ``page`` and wait until rendered."""
        page.goto(f"{self.base}{LUCI}{path}", wait_until="load")
        page.wait_for_function(DRAWN)

    def visit(
        self,
        path: str,
        window: Window,
        answers: Mapping[str, Mapping[str, object]] | None = None,
    ) -> list[str]:
        """Open the page at ``path`` in ``window``; say what went wrong.

        That is an uncaught error, an error logged, a page that crashed
        or was not drawn in time, a page drawn wider than the window, or
        a button drawn outside its card or without its whole label.
        A failed request is no error of the page's own: the status pages
        probe for tools that may be missing. ``answers`` stand in for
        the router's own, as in ``stand_in``.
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

        with (
            self.window(window) as page,
            nullcontext() if answers is None else stand_in(page, answers),
        ):
            page.on("console", logged)
            page.on("pageerror", raised)
            page.on("crash", crashed)
            try:
                self.draw(page, path)
                drawn, inner = cast("list[int]", page.evaluate(WIDTHS))
                if drawn > inner:
                    problems.append(f"drawn {drawn} px wide in a window of {inner}")
                problems.extend(
                    f"button cut: {label}" for label in page.evaluate(CUT_BUTTONS)
                )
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
