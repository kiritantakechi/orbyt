"""Fixtures of the publishing tests: a run that publishes from here."""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.publishing import Publisher

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def publisher(tmp_path: Path) -> Publisher:
    """Return a run that publishes, with nothing assembled yet."""
    return Publisher(tmp_path / "release", tmp_path / "bin")
