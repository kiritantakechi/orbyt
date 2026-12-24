"""Fixtures of the firmware tests: the web interface in a browser."""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests.device.browser import DRAW_TIMEOUT, session
from orbyt_tests.device.pages import longer_server_calls

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.device.browser import Session
    from orbyt_tests.device.router import Router


@pytest.fixture
def browser(router: Router) -> Iterator[Session]:
    """Yield a browser logged in to the router's web interface.

    A session of its own, which keeps nothing of the one before.
    """
    with longer_server_calls(router, DRAW_TIMEOUT), session(router.address) as opened:
        yield opened
