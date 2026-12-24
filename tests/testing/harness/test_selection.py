"""testing/harness: which tests run where, and in which order."""

import re
import sys

import pytest

from orbyt_tests import spec
from orbyt_tests.device.fixtures import in_order
from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR, TESTS_DIR
from orbyt_tests.model.workflows import Workflow

CAPABILITY = "testing/harness"
SUITE = REPO_DIR / "scripts" / "suite.sh"


@spec(CAPABILITY, "Tests that need the build tree", "The system suite on CI")
def test_ci_runs_the_build_tree_tests_where_the_tree_is() -> None:
    jobs = Workflow.load("build").run_jobs
    # The firmware job runs them against its tree, after its build...
    firmware = jobs["firmware/firmware"]
    assert "-m build_tree" in firmware.step("Build tree tests")["run"]
    names = [step.get("name") for step in firmware.own_steps]
    assert names.index("Build firmware") < names.index("Build tree tests")
    # ...and the system tests' suites leave them out.
    assert "just suite " in jobs["system-test/system-test"].step("System tests")["run"]
    assert '-m "not build_tree"' in SUITE.read_text(encoding="utf-8")


# What just unit-test deselects: the marks of what only just test runs
# (unit-tests-early D2), as scripts/unit-test.sh names them.
UNIT_TEST = REPO_DIR / "scripts" / "unit-test.sh"
NEEDS_BUILD = ("emulation", "test_environment", "build_tree")
# A collection run inside a test run writes no cache of its own.
COLLECT = ("-p", "no:cacheprovider")


def _collected(*args: str) -> list[str]:
    """Return the tests pytest collects from tests/ with ``args``.

    They are in the order it runs them.
    """
    result = process.run(
        sys.executable,
        "-m",
        "pytest",
        "--collect-only",
        "-q",
        *COLLECT,
        *args,
        cwd=TESTS_DIR,
    )
    return [line for line in result.splitlines() if "::" in line]


@spec(
    CAPABILITY, "Unit tests that need no build", "The unit tests in the check workflow"
)
def test_the_check_workflow_runs_the_unit_tests_that_need_no_build() -> None:
    runs = Workflow.load("check").jobs["check"].commands
    # In the job main's rules require, after the code standards, with no
    # build before it.
    assert runs.index("nix develop .#quality -c just check") < runs.index(
        "nix develop .#quality -c just unit-test"
    )
    (selection,) = re.findall(
        r"^DESELECTED='([^']*)'$", UNIT_TEST.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert selection == " and ".join(f"not {mark}" for mark in NEEDS_BUILD)
    early = set(_collected("unit", "-m", selection))
    assert early
    assert early.isdisjoint(_collected("unit", "-m", " or ".join(NEEDS_BUILD)))
    # A module whose fixtures read a build's emulator files is marked by
    # them, with no mark of its own.
    emulated = _collected("unit", "-m", "emulation")
    assert set(_collected("unit/test_releases.py")) <= set(emulated)


@spec(CAPABILITY, "Tests independent of their order", "The weekly run's order")
def test_the_weekly_run_turns_each_module_around() -> None:
    tests = {
        name: Workflow.load(name).jobs["system-test"] for name in ("build", "ubsan")
    }
    assert "reversed" not in tests["build"].definition["with"]
    assert tests["ubsan"].definition["with"]["reversed"] is True
    suite = Workflow.load("system-test").jobs["system-test"].step("System tests")
    assert "${{ inputs.reversed && '--reversed' || '' }}" in suite["run"]
    # The WAN's first two tests reset the router, which none may once
    # the rest keep it.
    nat = _collected("network/test_nat.py")
    wan = _collected("network/test_wan.py")
    assert _collected("network/test_nat.py", "network/test_wan.py", "--reversed") == [
        *nat[::-1],
        *wan[1::-1],
        *wan[:1:-1],
    ]


@spec(
    CAPABILITY,
    "Tests independent of their order",
    "A test that resets the router, behind one that keeps it",
)
@pytest.mark.parametrize(
    ("turned", "order"), [(False, "bdAC"), (True, "dbCA")], ids=["build", "weekly"]
)
def test_the_tests_that_keep_the_router_come_last(*, turned: bool, order: str) -> None:
    # A capital keeps the router.
    assert "".join(in_order("AbCd", keeps=str.isupper, turned=turned)) == order
