"""spec-coverage: map every spec scenario to its one test.

Each spec scenario maps to exactly one test or one entry in
``verified-elsewhere.toml``; anything uncovered is reported as
``MISSING``. Structural errors always fail:

* a ``@spec`` marker naming a scenario that does not exist;
* a scenario with more than one test, or with a test and an entry
  elsewhere;
* a spec test outside ``<domain>/test_<capability>.py``, or, where a
  capability's tests are several modules, one for each topic,
  ``<domain>/<capability>/test_<topic>.py``; one without exactly one
  ``@spec`` of that capability; or a ``@spec`` in ``unit/``;
* a harness module that no other harness module or test imports, that no
  string names (``python -m``) and that the tests' configuration does
  not name as an entry point or a plugin;
* a fixture defined in the root ``conftest.py``, which only composes the
  layers' plugins.

Every scenario of the archived specs (``openspec/specs``, the system as
built) must be covered; with ``--change NAME`` so must those of that
change in flight.
"""

import argparse
import ast
import contextlib
import io
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import override

import pytest
from pydantic import BaseModel, ConfigDict

from orbyt_tests.model.data import read_toml
from orbyt_tests.model.repository import REPO_DIR, TESTS_DIR
from orbyt_tests.model.specs import (
    Scenario,
    ScenarioId,
    capability_of_module,
    load_scenarios,
)

OPENSPEC_DIR = REPO_DIR / "openspec"
ELSEWHERE_FILE = "verified-elsewhere.toml"
UNIT_DOMAIN = "unit"
HARNESS = "orbyt_tests"
# A module named in the tests' configuration: an entry point, or a
# pytest plugin.
CONFIGURED = re.compile(rf"\b({HARNESS}(?:\.\w+)+)\b")


@dataclass(frozen=True, slots=True)
class TestRef:
    """One test function, with its parametrized cases and markers."""

    module: Path
    function: str
    specs: tuple[ScenarioId, ...]

    @override
    def __str__(self) -> str:
        """Render as ``module::function``."""
        return f"{self.module.as_posix()}::{self.function}"


class VerifiedElsewhere(BaseModel):
    """A scenario verified by the build or CI instead of a test.

    It also records what verifies the scenario.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    capability: str
    requirement: str
    scenario: str
    by: str

    @property
    def id(self) -> ScenarioId:
        """Return the scenario's identity."""
        return ScenarioId(self.capability, self.requirement, self.scenario)


class _Collector:
    """pytest plugin object that keeps the collected items."""

    def __init__(self) -> None:
        self.items: list[pytest.Item] = []

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.items = list(session.items)


def collect_tests(tests_dir: Path = TESTS_DIR) -> list[TestRef]:
    """Collect the suite unrun; return one TestRef per test function."""
    collector = _Collector()
    with contextlib.redirect_stdout(io.StringIO()):  # pytest's own collection listing
        status = pytest.main(
            [
                *(
                    "--collect-only",
                    "-qq",
                    # The plugins named here alone, as the tests' own
                    # configuration has it, in a tree without that too.
                    "--disable-plugin-autoload",
                    "-p",
                    "no:cacheprovider",
                    "-p",
                    "orbyt_tests.model.markers",
                ),
                *("--rootdir", str(tests_dir), str(tests_dir)),
            ],
            plugins=[collector],
        )
    if status not in {pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED}:
        msg = f"collecting the tests failed ({status})"
        raise SystemExit(msg)
    refs: dict[tuple[Path, str], TestRef] = {}
    for item in collector.items:
        module = item.path.relative_to(tests_dir)
        function = getattr(item, "originalname", item.name)
        specs = tuple(ScenarioId(*mark.args) for mark in item.iter_markers("spec"))
        refs.setdefault((module, function), TestRef(module, function, specs))
    return list(refs.values())


def load_elsewhere(tests_dir: Path = TESTS_DIR) -> dict[ScenarioId, str]:
    """Return build- or CI-verified scenarios with their verifier."""
    path = tests_dir / ELSEWHERE_FILE
    if not path.exists():
        return {}
    return {
        entry.id: entry.by for entry in read_toml(path, "scenario", VerifiedElsewhere)
    }


def structure_errors(tests: list[TestRef]) -> list[str]:
    """Return directory-layout and single-marker rule violations."""
    errors: list[str] = []
    places: dict[str, set[Path]] = defaultdict(set)
    for test in tests:
        if test.module.parts[0] == UNIT_DOMAIN:
            if test.specs:
                errors.append(f"{test}: tests in unit/ must not carry @spec")
            continue
        capability = capability_of_module(test.module)
        if capability is None:
            errors.append(
                f"{test}: spec tests live in <domain>/test_<capability>.py"
                " or <domain>/<capability>/test_<topic>.py"
            )
            continue
        places[capability].add(test.module.parent)
        if len(test.specs) != 1:
            errors.append(f"{test}: needs exactly one @spec, has {len(test.specs)}")
        elif test.specs[0].capability != capability:
            errors.append(
                f"{test}: @spec names {test.specs[0].capability}, "
                f"module is {capability}"
            )
    errors += [
        f"{capability}: its tests are one module or a directory of them, not both"
        for capability, parents in sorted(places.items())
        if len(parents) > 1
    ]
    return errors


def _sources(tests_dir: Path, suffix: str) -> list[Path]:
    """Return the files of ``tests_dir`` with ``suffix``.

    Environments and caches are left out.
    """
    return [
        path
        for path in sorted(tests_dir.rglob(f"*{suffix}"))
        if not any(
            part.startswith(".venv") or part == "__pycache__" for part in path.parts
        )
    ]


def _named(source: Path) -> set[str]:
    """Return the modules ``source`` imports or names.

    A name is a whole string, as after ``-m``.
    """
    named: set[str] = set()
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        match node:
            case ast.Import(names=aliases):
                named |= {alias.name for alias in aliases}
            case ast.ImportFrom(module=str(module), names=aliases):
                named |= {module, *(f"{module}.{alias.name}" for alias in aliases)}
            case ast.Constant(value=str(value)) if value.startswith(f"{HARNESS}."):
                named.add(value)
            case _:
                pass
    return named


def unused_modules(tests_dir: Path = TESTS_DIR) -> list[str]:
    """Return harness modules nothing imports, names or configures."""
    harness = tests_dir / HARNESS
    modules = {
        ".".join(path.relative_to(tests_dir).with_suffix("").parts): path
        for path in _sources(harness, ".py")
        if path.name != "__init__.py"
    }
    used = {
        name
        for source in _sources(tests_dir, ".toml")
        for name in CONFIGURED.findall(source.read_text(encoding="utf-8"))
    }
    for source in _sources(tests_dir, ".py"):
        own = ".".join(source.relative_to(tests_dir).with_suffix("").parts)
        used |= _named(source) - {own}
    return [
        f"{path.relative_to(tests_dir).as_posix()}: "
        "no harness module or test imports it"
        for name, path in sorted(modules.items())
        # python -m runs a package's __main__ by the package's name.
        if name.removesuffix(".__main__") not in used
    ]


def _is_fixture(decorator: ast.expr) -> bool:
    """Return whether ``decorator`` is pytest.fixture, called or not."""
    match decorator:
        case ast.Call(func=func):
            return _is_fixture(func)
        case ast.Attribute(attr="fixture") | ast.Name(id="fixture"):
            return True
        case _:
            return False


def root_fixtures(tests_dir: Path = TESTS_DIR) -> list[str]:
    """Return fixtures defined directly in the root ``conftest.py``."""
    conftest = tests_dir / "conftest.py"
    if not conftest.is_file():
        return []
    tree = ast.parse(conftest.read_text(encoding="utf-8"))
    return [
        f"conftest.py: defines the fixture {node.name}, "
        "which belongs to a layer's plugin"
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and any(_is_fixture(decorator) for decorator in node.decorator_list)
    ]


def coverage_errors(
    scenarios: list[Scenario], tests: list[TestRef], elsewhere: dict[ScenarioId, str]
) -> tuple[list[str], dict[ScenarioId, list[TestRef]]]:
    """Dangling markers and duplicates, with each scenario's tests."""
    known = {scenario.id for scenario in scenarios}
    by_scenario: dict[ScenarioId, list[TestRef]] = defaultdict(list)
    errors: list[str] = []
    for test in tests:
        for scenario_id in test.specs:
            if scenario_id in known:
                by_scenario[scenario_id].append(test)
            else:
                errors.append(f"{test}: @spec names no scenario: {scenario_id}")
    for scenario_id, found in sorted(by_scenario.items()):
        if len(found) > 1:
            errors.append(
                f"{scenario_id}: {len(found)} tests: {', '.join(map(str, found))}"
            )
    for scenario_id, by in sorted(elsewhere.items()):
        if scenario_id not in known:
            errors.append(f"verified-elsewhere.toml names no scenario: {scenario_id}")
        elif scenario_id in by_scenario:
            errors.append(f"{scenario_id}: has a test and is verified elsewhere ({by})")
    return errors, by_scenario


def main(argv: list[str] | None = None) -> int:
    """Print the coverage report and set the exit status.

    Exit 1 on structural errors or on uncovered required scenarios.
    """
    parser = argparse.ArgumentParser(
        prog="spec-coverage", description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "--change",
        action="append",
        default=[],
        metavar="NAME",
        help="require every scenario of this change to be covered (repeatable)",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="print the totals instead of every scenario",
    )
    parser.add_argument(
        "--openspec", type=Path, default=OPENSPEC_DIR, help=argparse.SUPPRESS
    )
    parser.add_argument("--tests", type=Path, default=TESTS_DIR, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    scenarios = load_scenarios(args.openspec)
    changes_dir = args.openspec / "changes"
    known_changes = {
        path.name
        for path in (changes_dir.iterdir() if changes_dir.is_dir() else ())
        if path.is_dir()
        and path.name != "archive"
        and any((path / "specs").glob("*/*/spec.md"))
    }
    unknown = sorted(set(args.change) - known_changes)
    if unknown:
        parser.error(f"no such change with specs: {', '.join(unknown)}")
    tests = collect_tests(args.tests.resolve())
    elsewhere = load_elsewhere(args.tests)
    errors = (
        structure_errors(tests) + unused_modules(args.tests) + root_fixtures(args.tests)
    )
    duplicate_errors, by_scenario = coverage_errors(scenarios, tests, elsewhere)
    errors += duplicate_errors

    missing: list[Scenario] = []
    totals: Counter[str] = Counter()
    for scenario in sorted(scenarios, key=lambda s: (s.change or "", s.id)):
        if (found := by_scenario.get(scenario.id)) is not None:
            status, detail = "covered", str(found[0])
        elif (by := elsewhere.get(scenario.id)) is not None:
            status, detail = "elsewhere", by
        else:
            status, detail = "MISSING", ""
            if scenario.change is None or scenario.change in args.change:
                missing.append(scenario)
        totals[status] += 1
        if not args.summary:
            print(f"{status:<10} {scenario.id}  {detail}".rstrip())
    if args.summary:
        print(
            ", ".join(
                f"{totals[status]} {status}"
                for status in ("covered", "elsewhere", "MISSING")
            )
        )

    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    for scenario in missing:
        change = "" if scenario.change is None else f"{scenario.change}: "
        print(f"error: {change}no test for {scenario.id}", file=sys.stderr)
    return 1 if errors or missing else 0


if __name__ == "__main__":
    sys.exit(main())
