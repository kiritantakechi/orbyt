"""Read spec scenarios from the OpenSpec tree.

A capability lives at ``specs/<domain>/<name>/spec.md``: once archived
under ``openspec/specs``, and while in flight as a delta under
``openspec/changes/<change>/specs``. Requirements are ``###
Requirement:`` headings and scenarios are ``#### Scenario:`` headings
below them. Deltas group requirements under ``##
ADDED|MODIFIED|REMOVED|RENAMED Requirements``; a removed requirement
has no scenarios to verify, a modified requirement replaces the
archived requirement's scenarios, and a renamed requirement carries the
archived scenarios under its new name unless also modified.
"""

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, override

if TYPE_CHECKING:
    from pathlib import Path

_SECTION = re.compile(r"^## (?P<kind>ADDED|MODIFIED|REMOVED|RENAMED) Requirements\s*$")
_REQUIREMENT = re.compile(r"^### Requirement:\s*(?P<name>.+?)\s*$")
_SCENARIO = re.compile(r"^#### Scenario:\s*(?P<name>.+?)\s*$")
_RENAME = re.compile(
    r"^-\s*(?P<end>FROM|TO):\s*`?###\s*Requirement:\s*(?P<name>.+?)`?\s*$"
)


@dataclass(frozen=True, slots=True, order=True)
class ScenarioId:
    """A scenario's address: capability, requirement and name."""

    capability: str
    requirement: str
    scenario: str

    @override
    def __str__(self) -> str:
        """Render as ``capability / requirement / scenario``."""
        return f"{self.capability} / {self.requirement} / {self.scenario}"


@dataclass(frozen=True, slots=True)
class Scenario:
    """A scenario and where it is specified."""

    id: ScenarioId
    change: str | None
    source: Path


def _capability(spec_file: Path, specs_dir: Path) -> str:
    return spec_file.parent.relative_to(specs_dir).as_posix()


def _parse_section_requirements(spec_file: Path, kind: str) -> set[str]:
    """Return the requirement names under ``## <kind> Requirements``."""
    found: set[str] = set()
    active = False
    for line in spec_file.read_text(encoding="utf-8").splitlines():
        if section := _SECTION.match(line):
            active = section["kind"] == kind
        elif active and (heading := _REQUIREMENT.match(line)):
            found.add(str(heading["name"]))
    return found


def parse_spec(spec_file: Path, capability: str, change: str | None) -> list[Scenario]:
    """Return a spec file's scenarios, skipping removed requirements."""
    scenarios: list[Scenario] = []
    requirement: str | None = None
    removed = False
    for line in spec_file.read_text(encoding="utf-8").splitlines():
        if section := _SECTION.match(line):
            removed = section["kind"] == "REMOVED"
            requirement = None
        elif heading := _REQUIREMENT.match(line):
            requirement = None if removed else str(heading["name"])
        elif (heading := _SCENARIO.match(line)) and requirement is not None:
            scenario_id = ScenarioId(capability, requirement, str(heading["name"]))
            scenarios.append(Scenario(scenario_id, change, spec_file))
    return scenarios


def parse_modifications(spec_file: Path) -> set[str]:
    """Return the requirements a delta modifies."""
    return _parse_section_requirements(spec_file, "MODIFIED")


def parse_removals(spec_file: Path) -> set[str]:
    """Return the requirements a delta removes."""
    return _parse_section_requirements(spec_file, "REMOVED")


def parse_renames(spec_file: Path) -> dict[str, str]:
    """Return the requirements a delta renames, old name to new."""
    renames: dict[str, str] = {}
    renamed = False
    old: str | None = None
    for line in spec_file.read_text(encoding="utf-8").splitlines():
        if section := _SECTION.match(line):
            renamed = section["kind"] == "RENAMED"
        elif renamed and (end := _RENAME.match(line)):
            if end["end"] == "FROM":
                old = str(end["name"])
            elif old is not None:
                renames[old] = str(end["name"])
                old = None
    return renames


def load_scenarios(openspec_dir: Path) -> list[Scenario]:
    """Return every scenario of archived specs and active changes.

    An active change's ``MODIFIED`` requirement supersedes the archived
    requirement's scenarios so scenarios added, renamed or dropped by
    the delta take effect without double-counting; any scenario whose
    ``ScenarioId`` already lives in ``openspec/specs`` keeps
    ``change=None`` so coverage stays enforced before the change is
    archived. A ``RENAMED`` requirement keeps its archived scenarios
    under the new name unless also modified, and a ``REMOVED``
    requirement has none.
    """
    changes = openspec_dir / "changes"
    deltas = (
        [
            (change_dir.name, _capability(spec_file, change_dir / "specs"), spec_file)
            for change_dir in sorted(
                p for p in changes.iterdir() if p.is_dir() and p.name != "archive"
            )
            for spec_file in sorted((change_dir / "specs").glob("*/*/spec.md"))
        ]
        if changes.is_dir()
        else []
    )
    renamed = {
        (capability, old): new
        for _, capability, spec_file in deltas
        for old, new in parse_renames(spec_file).items()
    }
    removed = {
        (capability, name)
        for _, capability, spec_file in deltas
        for name in parse_removals(spec_file)
    }
    modified = {
        (capability, name)
        for _, capability, spec_file in deltas
        for name in parse_modifications(spec_file)
    }
    delta_scenarios = [
        scenario
        for change, capability, spec_file in deltas
        for scenario in parse_spec(spec_file, capability, change=change)
    ]
    superseded = (
        removed
        | modified
        | {(s.id.capability, s.id.requirement) for s in delta_scenarios}
    )
    archived = openspec_dir / "specs"
    archived_scenarios = [
        scenario
        for spec_file in sorted(archived.glob("*/*/spec.md"))
        for scenario in parse_spec(
            spec_file, _capability(spec_file, archived), change=None
        )
    ]
    archived_ids = {scenario.id for scenario in archived_scenarios}
    scenarios: list[Scenario] = []
    for scenario in archived_scenarios:
        key = (scenario.id.capability, scenario.id.requirement)
        if key in superseded:
            continue
        if (new := renamed.get(key)) is not None:
            if (scenario.id.capability, new) in superseded:
                continue
            scenarios.append(
                replace(scenario, id=replace(scenario.id, requirement=new))
            )
        else:
            scenarios.append(scenario)
    scenarios.extend(
        replace(scenario, change=None) if scenario.id in archived_ids else scenario
        for scenario in delta_scenarios
    )
    return scenarios


def capability_of_module(module: Path) -> str | None:
    """Return the capability a test module is of, by its place.

    That is ``<domain>/<name>`` for ``<domain>/test_<name>.py``, and for
    each ``<domain>/<name>/test_<topic>.py``. Underscores in the name
    become hyphens.
    """
    if not module.match("test_*.py"):
        return None
    match module.with_suffix("").parts:
        case (domain, test):
            name = test.removeprefix("test_")
        case (domain, name, _):
            pass
        case _:
            return None
    return f"{domain}/{name.replace('_', '-')}"
