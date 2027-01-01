"""services/web-terminal: the terminal's page in a browser."""

from typing import TYPE_CHECKING, cast

from orbyt_tests import spec
from orbyt_tests.device.browser import DESKTOP
from orbyt_tests.device.pages import ORBYT_TERMINAL
from orbyt_tests.services.terminal import PROMPT, ROOT, WHOAMI

if TYPE_CHECKING:
    from playwright.sync_api import Request

    from orbyt_tests.device.browser import Session
    from orbyt_tests.model.data import JSONObject

CAPABILITY = "services/web-terminal"
PAGE = "admin/system/orbyt-terminal"
# The page's request for the output of the shell it has just opened.
FOLLOWED = f"**/subscribe/{ORBYT_TERMINAL}.*"


@spec(CAPABILITY, "The terminal in the web interface", "A shell after another")
def test_a_shell_after_another_has_the_size_drawn(browser: Session) -> None:
    told: list[int] = []

    def sent(request: Request) -> None:
        """Note each number of rows that the page gives its shell."""
        calls = cast("JSONObject | list[JSONObject] | None", request.post_data_json)
        for call in calls if isinstance(calls, list) else [calls or {}]:
            _, name, operation, arguments = call.get("params", [None] * 4)
            if (name, operation) in {
                (ORBYT_TERMINAL, "open"),
                (ORBYT_TERMINAL, "resize"),
            }:
                told.append(arguments["rows"])

    with browser.window(DESKTOP) as page:
        page.on("request", sent)
        browser.draw(page, PAGE)
        drawn = page.locator(".xterm-rows")
        drawn.get_by_text(PROMPT).wait_for()
        page.keyboard.type("exit\n")
        # What says that it ended takes rows from the terminal, and
        # gives them back while the next shell starts.
        again = page.get_by_role("button", name="Open a new terminal")
        with page.expect_request(FOLLOWED):
            again.click()
        page.keyboard.type(f"{WHOAMI}\n")
        drawn.get_by_text(ROOT).wait_for()
        assert told[-1] == drawn.locator("> div").count()
