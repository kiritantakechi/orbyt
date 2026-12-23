"""How a suite of tests/suites.toml runs (scripts/suite.sh).

The script runs among stand-ins of what it hands the suite on to, which
print how they were called.
"""

import os
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR, TESTS_DIR
from orbyt_tests.model.suites import Suite, load_suites

if TYPE_CHECKING:
    from pathlib import Path

SCRIPTS = REPO_DIR / "scripts"
CALLED = """#!/bin/sh
echo "${0##*/}" "$@" "backend=${ORBYT_PROXY_BACKEND}" "token=${GH_TOKEN-}"
"""


@pytest.fixture
def suite_script(tmp_path: Path) -> Path:
    """Return suite.sh beside the stand-ins."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("lib", "suite.sh"):
        (scripts / name).symlink_to(SCRIPTS / name)
    for name in ("test.sh", "drill-base.sh"):
        (scripts / name).write_text(CALLED, encoding="utf-8")
        (scripts / name).chmod(0o755)
    (tmp_path / "tests").symlink_to(TESTS_DIR)
    return scripts / "suite.sh"


def _run(script: Path, *args: str) -> list[str]:
    """Return the lines of the scripts that suite.sh called."""
    return process.run(script, *args, env=os.environ | {"GH_TOKEN": "a"}).splitlines()


def _tests(suite: Suite, profile: str, *args: str) -> str:
    """Return the line of the suite's tests, run on ``profile``."""
    called = ["test.sh", "r4s", profile, *suite.tests, "-m", "not build_tree", "-rs"]
    return " ".join([*called, *args, f"backend={suite.backend}", "token="])


@pytest.mark.parametrize("suite", load_suites(), ids=lambda suite: suite.name)
def test_a_suite_runs_its_modules_on_its_backend(
    suite: Suite, suite_script: Path
) -> None:
    # The ubsan profile's builds follow no release: each starts from
    # itself.
    assert _run(suite_script, "r4s", "ubsan", suite.name, "--last-failed") == [
        _tests(suite, "ubsan", "--last-failed")
    ]


def test_the_drill_starts_from_the_latest_release(suite_script: Path) -> None:
    (drill,) = [suite for suite in load_suites() if suite.base == "release"]
    # The base alone sees the token, which reads the release.
    assert _run(suite_script, "r4s", "ci", drill.name) == [
        f"drill-base.sh r4s backend={drill.backend} token=a",
        _tests(drill, "drill-base"),
    ]


def test_an_unknown_suite_is_refused(suite_script: Path) -> None:
    result = process.result(suite_script, "r4s", "ci", "none")
    assert result.returncode == 1
    known = " ".join(suite.name for suite in load_suites())
    assert result.stderr == f"error: no suite 'none' (suites: {known})\n"
