"""Fixtures for configuration-push tests."""

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.sandbox import cloudflare, cloudflare_edge
from orbyt_tests.services import ddns
from orbyt_tests.services.pushed import Pushed
from orbyt_tests.services.vpn import clear

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.services.online import Online


@pytest.fixture(scope="module")
def pushed(
    trusted_ca: Online, harness_key: Path, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Pushed]:
    """Push the private configuration to the module's router.

    Each test pushes what it changed and discards it after.
    """
    network = trusted_ca.network
    clear(network)
    try:
        # tailscaled loads trusted CAs once at startup, after the test
        # CA is installed.
        trusted_ca.router.run("/etc/init.d/tailscale restart")
        pushed = Pushed.create(
            trusted_ca, harness_key, tmp_path_factory.mktemp("config")
        )
        first = pushed.push()
        if first.returncode != 0:
            pytest.fail(f"the first push failed: {first.stderr}")
        # Wait for initial certificate issuance before running tests.
        pushed.wait_issued()
        yield replace(pushed, first=first.stderr)
    finally:
        clear(network)
        cloudflare.write(network.layout.cloudflare, ddns.account())
        cloudflare_edge.forget(network.layout.cloudflare_edge)
