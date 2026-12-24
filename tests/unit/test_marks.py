"""Unit tests of scripts/marks.sh on the paths it reads."""

from typing import TYPE_CHECKING

from orbyt_tests.model import process
from orbyt_tests.model.repository import SCRIPTS_DIR

if TYPE_CHECKING:
    from pathlib import Path


def test_a_path_that_cannot_be_read_fails_the_check(tmp_path: Path) -> None:
    missing = tmp_path / "feed"
    result = process.result(SCRIPTS_DIR / "marks.sh", missing)
    assert result.returncode != 0
    assert f"cannot read every template under {missing}" in result.stderr
