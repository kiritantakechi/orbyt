"""Fixtures of the unit tests of the router's Tailscale."""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.fake_tailscale import Router, Tailscaled

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture
def router(tmp_path: Path) -> Router:
    """Return a router as it ships, whose tailscaled does not run."""
    return Router.create(tmp_path / "router")


@pytest.fixture
def tailscaled(router: Router) -> Iterator[Tailscaled]:
    """Yield the router's tailscaled, a node that is not logged in."""
    with Tailscaled.running(router) as server:
        yield server
