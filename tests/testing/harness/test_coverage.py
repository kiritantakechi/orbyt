"""testing/harness: the report of which test holds which scenario."""

import shutil
import sys
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.repository import TESTS_DIR

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

CAPABILITY = "testing/harness"
DEMO_SPEC = """## ADDED Requirements

### Requirement: Demo
#### Scenario: covered one
- **WHEN** a
- **THEN** b

#### Scenario: missing one
- **WHEN** a
- **THEN** b
"""
COVERED_TEST = """from orbyt_tests import spec


@spec("demo/widget", "Demo", "covered one")
def test_covered() -> None:
    pass
"""


def _python(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return process.result(sys.executable, *args, cwd=cwd)


@pytest.fixture
def demo(tmp_path: Path) -> tuple[Path, Path]:
    """Return an OpenSpec tree with one change and a tests tree.

    The tests cover half of the change.
    """
    openspec = tmp_path / "openspec"
    (openspec / "specs").mkdir(parents=True)
    spec_file = (
        openspec / "changes" / "demo-change" / "specs" / "demo" / "widget" / "spec.md"
    )
    spec_file.parent.mkdir(parents=True)
    spec_file.write_text(DEMO_SPEC, encoding="utf-8")
    tests = tmp_path / "tests"
    (tests / "demo").mkdir(parents=True)
    (tests / "demo" / "test_widget.py").write_text(COVERED_TEST, encoding="utf-8")
    return openspec, tests


def _coverage(
    openspec: Path, tests: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    return _python(
        *("-m", "orbyt_tests.model.coverage"),
        *("--openspec", str(openspec), "--tests", str(tests)),
        *args,
        cwd=tests,
    )


@spec(CAPABILITY, "One test per spec scenario", "Generate coverage report")
def test_the_coverage_report_names_covered_and_missing_scenarios(
    demo: tuple[Path, Path],
) -> None:
    openspec, tests = demo
    result = _coverage(openspec, tests, "--change", "demo-change")
    assert (
        "covered    demo/widget / Demo / covered one  demo/test_widget.py::test_covered"
        in (result.stdout)
    )
    assert "MISSING    demo/widget / Demo / missing one" in result.stdout
    assert "demo-change: no test for demo/widget / Demo / missing one" in result.stderr
    assert result.returncode == 1
    # Archived, the spec is the system as built: its scenarios need
    # their tests without being named.
    change = openspec / "changes" / "demo-change"
    (change / "specs" / "demo").rename(openspec / "specs" / "demo")
    shutil.rmtree(change)
    archived = _coverage(openspec, tests)
    assert "MISSING    demo/widget / Demo / missing one" in archived.stdout
    assert "error: no test for demo/widget / Demo / missing one" in archived.stderr
    assert archived.returncode == 1


@spec(CAPABILITY, "One test per spec scenario", "Marker names a missing scenario")
def test_dangling_marker_fails(demo: tuple[Path, Path]) -> None:
    openspec, tests = demo
    module = tests / "demo" / "test_widget.py"
    module.write_text(
        module.read_text(encoding="utf-8").replace("covered one", "no such scenario"),
        encoding="utf-8",
    )
    result = _coverage(openspec, tests)
    assert result.returncode == 1
    assert "demo/test_widget.py::test_covered: @spec names no scenario" in result.stderr


@spec(
    CAPABILITY,
    "A scenario's test in its capability's place",
    "A test in another capability's module",
)
def test_a_test_in_the_wrong_place_fails(demo: tuple[Path, Path]) -> None:
    openspec, tests = demo
    module = tests / "demo" / "test_widget.py"
    gadget = module.rename(module.with_name("test_gadget.py"))
    result = _coverage(openspec, tests)
    assert result.returncode == 1
    assert (
        "demo/test_gadget.py::test_covered: "
        "@spec names demo/widget, module is demo/gadget" in result.stderr
    )
    # A directory of its modules will do, but not beside its module.
    topic = tests / "demo" / "widget" / "test_topic.py"
    topic.parent.mkdir()
    gadget.rename(topic)
    assert "error:" not in _coverage(openspec, tests).stderr
    module.write_text(COVERED_TEST, encoding="utf-8")
    result = _coverage(openspec, tests)
    assert result.returncode == 1
    assert (
        "demo/widget: its tests are one module or a directory of them, "
        "not both" in result.stderr
    )


@spec(
    CAPABILITY, "Fixtures in their layer", "Fixture defined in the root configuration"
)
def test_a_fixture_in_the_root_configuration_fails(demo: tuple[Path, Path]) -> None:
    openspec, tests = demo
    shutil.copytree(TESTS_DIR / "orbyt_tests", tests / "orbyt_tests")
    (tests / "conftest.py").write_text(
        "import pytest\n\n\n@pytest.fixture(scope='session')\n"
        "def local() -> int:\n    return 1\n",
        encoding="utf-8",
    )
    result = _coverage(openspec, tests)
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "conftest.py: defines the fixture local" in output, output
