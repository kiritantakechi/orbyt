"""Unit tests of OpenSpec scenario and delta parsing."""

from pathlib import Path

import pytest

from orbyt_tests.model.specs import (
    ScenarioId,
    capability_of_module,
    load_scenarios,
    parse_modifications,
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
#### Scenario: kept scenario
- **WHEN** a
- **THEN** b

#### Scenario: added scenario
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

### Requirement: Changed
#### Scenario: kept scenario
- **WHEN** a
- **THEN** b

#### Scenario: dropped scenario
- **WHEN** a
- **THEN** b

### Requirement: Gone
#### Scenario: never verified
- **WHEN** a
- **THEN** b
"""


def _write_tree(tmp_path: Path, archived_text: str, delta_text: str) -> Path:
    archived = tmp_path / "specs" / "demo" / "widget" / "spec.md"
    delta = (
        tmp_path / "changes" / "demo-change" / "specs" / "demo" / "widget" / "spec.md"
    )
    for path, text in ((archived, archived_text), (delta, delta_text)):
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    return delta


def test_parse_spec_skips_removed_requirements(tmp_path: Path) -> None:
    spec_file = tmp_path / "spec.md"
    spec_file.write_text(DELTA, encoding="utf-8")
    scenarios = parse_spec(spec_file, "demo/widget", change="demo-change")
    assert [scenario.id for scenario in scenarios] == [
        ScenarioId("demo/widget", "Kept", "first"),
        ScenarioId("demo/widget", "Kept", "second"),
        ScenarioId("demo/widget", "Changed", "kept scenario"),
        ScenarioId("demo/widget", "Changed", "added scenario"),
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
    delta = _write_tree(tmp_path, ARCHIVED, DELTA)
    assert parse_renames(delta) == {"Old name": "New name"}
    archived_ids = [
        scenario.id for scenario in load_scenarios(tmp_path) if scenario.change is None
    ]
    assert archived_ids == [ScenarioId("demo/widget", "New name", "fourth")]


def test_a_removed_requirement_needs_no_test(tmp_path: Path) -> None:
    delta = _write_tree(tmp_path, ARCHIVED, DELTA)
    assert parse_removals(delta) == {"Gone"}
    assert all(
        scenario.id.requirement != "Gone" for scenario in load_scenarios(tmp_path)
    )


def test_a_modified_requirement_supersedes_archived_scenarios(tmp_path: Path) -> None:
    delta = _write_tree(tmp_path, ARCHIVED, DELTA)
    assert parse_modifications(delta) == {"Changed"}
    changed = [
        (scenario.id.scenario, scenario.change)
        for scenario in load_scenarios(tmp_path)
        if scenario.id.requirement == "Changed"
    ]
    assert changed == [
        ("kept scenario", "demo-change"),
        ("added scenario", "demo-change"),
    ]


def test_a_renamed_and_modified_requirement_uses_delta_scenarios(
    tmp_path: Path,
) -> None:
    renamed_and_modified = """# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Old name`
- TO: `### Requirement: New name`

## MODIFIED Requirements

### Requirement: New name
#### Scenario: updated scenario
- **WHEN** a
- **THEN** b
"""
    _write_tree(tmp_path, ARCHIVED, renamed_and_modified)
    found = [
        (scenario.id.scenario, scenario.change)
        for scenario in load_scenarios(tmp_path)
        if scenario.id.requirement in {"Old name", "New name"}
    ]
    assert found == [("updated scenario", "demo-change")]


def test_a_synced_added_requirement_is_not_counted_twice(tmp_path: Path) -> None:
    synced_archived = (
        ARCHIVED
        + "\n### Requirement: Kept\n#### Scenario: first\n- **WHEN** a\n- **THEN** b\n"
        "\n#### Scenario: second\n- **WHEN** a\n- **THEN** b\n"
    )
    _write_tree(tmp_path, synced_archived, DELTA)
    kept = [
        (scenario.id.scenario, scenario.change)
        for scenario in load_scenarios(tmp_path)
        if scenario.id.requirement == "Kept"
    ]
    assert kept == [("first", "demo-change"), ("second", "demo-change")]
