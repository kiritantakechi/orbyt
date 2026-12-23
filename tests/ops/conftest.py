"""Fixtures of the config-push tests (r4s-release-pipeline D6)."""

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.sandbox import cloudflare_edge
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
    # tailscaled loads the trusted CAs once: after the test CA came.
    trusted_ca.router.run("/etc/init.d/tailscale restart")
    pushed = Pushed.create(trusted_ca, harness_key, tmp_path_factory.mktemp("config"))
    first = pushed.push()
    if first.returncode != 0:
        pytest.fail(f"the first push failed: {first.stderr}")
    # The tests start once the certificate's issuance is over.
    pushed.wait_issued()
    yield replace(pushed, first=first.stderr)
    clear(network)
    cloudflare_edge.forget(network.layout.cloudflare_edge)
