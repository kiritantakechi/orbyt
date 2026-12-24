"""Fixtures of the device sync's tests: releases for a router to take.

A module's router is online, resolves and trusts the emulated internet,
and runs the proxy with the tests' model, which routes the stand-in for
GitHub through the proxy as an administrator routes GitHub.
"""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests.services.sync import Releases

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.device.storage import Disk
    from orbyt_tests.model.boards import Board
    from orbyt_tests.model.keys import Keys
    from orbyt_tests.services.online import Online


@pytest.fixture(scope="module")
def without_repository(
    proxy: Online,
    trusted_ca: Online,
    board: Board,
    signed_boards: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Releases]:
    """Point the router at the stand-in, before it has a data disk."""
    del trusted_ca  # requested for the router's trust in the stand-in
    directory = tmp_path_factory.mktemp("sync")
    with Releases.serve(proxy, board, signed_boards, directory) as served:
        yield served


@pytest.fixture(scope="module")
def repository(without_repository: Releases, data_disk: Disk) -> Releases:
    """Give the router its data disk, and with it the repository."""
    del data_disk  # the local repository's place
    without_repository.settled()
    return without_repository


@pytest.fixture
def signer(release_keys: Keys | None) -> Keys:
    """Return the session's release keys, to sign a manifest anew with.

    Skip the test where the router trusts others, whose private halves
    the session has not.
    """
    if release_keys is None:
        pytest.skip("signing a manifest anew needs the session's release keys")
    return release_keys
