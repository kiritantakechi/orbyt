"""Fixtures of the proxy's tests (r4s-ebpf-datapath D11)."""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests.services.proxy import proxy_start
from orbyt_tests.services.subscription import subscribe, unsubscribe

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.services.online import Online


@pytest.fixture
def proxy_restored(proxy: Online) -> Iterator[Online]:
    """Restore the test model and restart the backend after the test.

    For a test that alters either.
    """
    yield proxy
    proxy_start(proxy.router)


@pytest.fixture
def subscribed(proxy: Online, trusted_ca: Online) -> Iterator[Online]:
    """Have the proxy's model name the subscription for the test."""
    del trusted_ca  # the stand-in's certificate
    subscribe(proxy)
    yield proxy
    unsubscribe(proxy)
