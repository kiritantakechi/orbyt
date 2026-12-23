"""Unit tests of orbyt_tests.model.specs.

They read scenarios from OpenSpec deltas.
"""

from pathlib import Path

import pytest

from orbyt_tests.model.specs import (
    ScenarioId,
    capability_of_module,
    load_scenarios,
    parse_removals,
    parse_renames,
    parse_spec,
)

DELTA = """# Spec Delta

## ADDED Requirements

### Requirement: Kept
Text.

#### Scenario: first
- **WHEN** a
- **THEN** b

#### Scenario: second
- **WHEN** a
- **THEN** b

## REMOVED Requirements

### Requirement: Gone
#### Scenario: never verified
- **WHEN** a
- **THEN** b

## MODIFIED Requirements

### Requirement: Changed
#### Scenario: third
- **WHEN** a
- **THEN** b

## RENAMED Requirements

- FROM: `### Requirement: Old name`
- TO: `### Requirement: New name`
"""
ARCHIVED = """# widget Specification

### Requirement: Old name
#### Scenario: fourth
- **WHEN** a
- **THEN** b

### Requirement: Gone
#### Scenario: never verified
- **WHEN** a
- **THEN** b
"""


def test_parse_spec_skips_removed_requirements(tmp_path: Path) -> None:
    spec_file = tmp_path / "spec.md"
    spec_file.write_text(DELTA, encoding="utf-8")
    scenarios = parse_spec(spec_file, "demo/widget", change="demo-change")
    assert [scenario.id for scenario in scenarios] == [
        ScenarioId("demo/widget", "Kept", "first"),
        ScenarioId("demo/widget", "Kept", "second"),
        ScenarioId("demo/widget", "Changed", "third"),
    ]
    assert {scenario.change for scenario in scenarios} == {"demo-change"}


@pytest.mark.parametrize(
    ("module", "capability"),
    [
        ("firmware/test_base_system.py", "firmware/base-system"),
        ("storage/data_disk/test_snapshots.py", "storage/data-disk"),
        ("firmware/helpers.py", None),
        ("storage/data_disk/conftest.py", None),
        ("storage/data_disk/deep/test_snapshots.py", None),
    ],
)
def test_a_module_s_place_names_its_capability(
    module: str, capability: str | None
) -> None:
    assert capability_of_module(Path(module)) == capability


def test_a_renamed_requirement_keeps_its_scenarios(tmp_path: Path) -> None:
    archived = tmp_path / "specs" / "demo" / "widget" / "spec.md"
    delta = (
        tmp_path / "changes" / "demo-change" / "specs" / "demo" / "widget" / "spec.md"
    )
    for path, text in ((archived, ARCHIVED), (delta, DELTA)):
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    assert parse_renames(delta) == {"Old name": "New name"}
    archived_ids = [
        scenario.id for scenario in load_scenarios(tmp_path) if scenario.change is None
    ]
    assert archived_ids == [ScenarioId("demo/widget", "New name", "fourth")]


def test_a_removed_requirement_needs_no_test(tmp_path: Path) -> None:
    # The change in flight removes it, and its tests with it.
    archived = tmp_path / "specs" / "demo" / "widget" / "spec.md"
    delta = (
        tmp_path / "changes" / "demo-change" / "specs" / "demo" / "widget" / "spec.md"
    )
    for path, text in ((archived, ARCHIVED), (delta, DELTA)):
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    assert parse_removals(delta) == {"Gone"}
    assert all(
        scenario.id.requirement != "Gone" for scenario in load_scenarios(tmp_path)
    )
