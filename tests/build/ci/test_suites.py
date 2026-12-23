"""build/ci: the system tests split into suites (tests/suites.toml)."""

import importlib.util
import json
from collections import Counter
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR, TESTS_DIR
from orbyt_tests.model.suites import load_suites
from orbyt_tests.model.workflows import Workflow
from orbyt_tests.services.proxy import BACKENDS
from orbyt_tests.services.sing_box import SING_BOX

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    import pytest

CAPABILITY = "build/ci"
SCRIPTS = REPO_DIR / "scripts"


def _backends(marks: Iterable[pytest.Mark]) -> set[str] | None:
    """Return the backends the marks name, None if none names any."""
    named = [mark.args for mark in marks if mark.name == "proxy_backend"]
    return {str(name) for args in named for name in args} if named else None


def _marks(owner: object) -> list[pytest.Mark]:
    """Return a module's or a test's marks."""
    marks = getattr(owner, "pytestmark", [])
    return [
        getattr(mark, "mark", mark)
        for mark in (marks if isinstance(marks, list) else [marks])
    ]


def _declared() -> dict[Path, set[str]]:
    """Return the backends each test module is for, by its own mark.

    A module that names none is for the default alone. A test within
    it may be for fewer, not for another.
    """
    declared = {}
    for path in sorted(TESTS_DIR.glob("[a-z]*/**/test_*.py")):
        loader = importlib.util.spec_from_file_location(path.stem, path)
        assert loader is not None
        assert loader.loader is not None
        module = importlib.util.module_from_spec(loader)
        loader.loader.exec_module(module)
        backends = _backends(_marks(module)) or {SING_BOX.name}
        for name, test in vars(module).items():
            if name.startswith("test_"):
                own = _backends(_marks(test)) or backends
                assert own <= backends, f"{path.name}: no suite runs {name}"
        declared[path.relative_to(TESTS_DIR)] = backends
    return declared


@spec(CAPABILITY, "System tests within job time limits", "Every test in one job")
def test_every_test_module_runs_in_one_job() -> None:
    selected = Counter(
        (module, suite.backend) for suite in load_suites() for module in suite.modules
    )
    assert selected == Counter(
        (module, backend)
        for module, backends in _declared().items()
        for backend in backends
    )
    # CI runs each suite on every board's build, in a job of its own.
    names = [suite.name for suite in load_suites()]
    assert json.loads(process.run(SCRIPTS / "suites.sh")) == names
    assert len(set(names)) == len(names)
    matrix = Workflow.load("system-test").jobs["system-test"].definition["strategy"]
    assert matrix["matrix"] == {
        "board": "${{ fromJSON(inputs.boards) }}",
        "suite": "${{ fromJSON(inputs.suites) }}",
    }


@spec(
    CAPABILITY,
    "System tests within job time limits",
    "The proxy's tests against each backend",
)
def test_the_proxy_s_tests_run_against_each_backend() -> None:
    each = {
        module for module, backends in _declared().items() if backends == set(BACKENDS)
    }
    assert each
    for backend in BACKENDS:
        run = {
            module
            for suite in load_suites()
            if suite.backend == backend
            for module in suite.modules
        }
        assert each <= run, backend
