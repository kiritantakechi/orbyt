"""Unit tests of scripts/github-audit.sh against a stand-in gh.

The stand-in answers ``gh api <path> [--jq <filter>]`` with the JSON
file named after the path, as GitHub's API would for a repository set up
that way.
"""

import json
import os
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model import process
from orbyt_tests.model.github import REPOSITORY
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

    from orbyt_tests.model.data import JSONObject

AUDIT = REPO_DIR / "scripts" / "github-audit.sh"
PUSH_CREDENTIAL = "BUMP_PUSH_TOKEN"
GH = """#!/bin/sh
[ "$1" = api ] || exit 1
file="$(dirname -- "$0")/$(printf '%s' "$2" | tr / _).json"
[ -f "${file}" ] || exit 1
if [ "${3:-}" = --jq ]; then jq -r "$4" "${file}"; else cat "${file}"; fi
"""


RELEASE_TAGS = "refs/tags/r*"
TAG_RULESET = 7


def _tag_ruleset(
    *,
    enforcement: str = "active",
    include: tuple[str, ...] = (RELEASE_TAGS,),
    exclude: tuple[str, ...] = (),
    rules: tuple[str, ...] = ("deletion", "update", "non_fast_forward"),
    bypass_actors: tuple[dict[str, object], ...] = (),
) -> JSONObject:
    """Return the API's answers for the repository's one tag ruleset."""
    base = f"repos/{REPOSITORY}/rulesets"
    return {
        base: [{"id": TAG_RULESET, "target": "tag", "enforcement": enforcement}],
        f"{base}/{TAG_RULESET}": {
            "name": "release tags",
            "bypass_actors": list(bypass_actors),
            "conditions": {
                "ref_name": {"include": list(include), "exclude": list(exclude)}
            },
            "rules": [{"type": rule} for rule in rules],
        },
    }


def _settings(
    *,
    reviewers: int = 1,
    admins_bypass: bool = False,
    branches: tuple[str, ...] = ("main", "bump/*"),
    has_push: bool = True,
    immutable: bool = True,
) -> JSONObject:
    """Return the API's answers for a repository the pipeline needs.

    ``has_push`` says whether the bump's push token is among its
    secrets, ``immutable`` whether its releases are immutable.
    """
    base = f"repos/{REPOSITORY}"
    names = [PUSH_CREDENTIAL] if has_push else []
    secrets = {f"{base}/actions/secrets/{name}": {"name": name} for name in names}
    return {
        **secrets,
        **_tag_ruleset(),
        f"{base}/immutable-releases": {
            "enabled": immutable,
            "enforced_by_owner": False,
        },
        f"{base}/actions/secrets": {
            "total_count": len(names),
            "secrets": [{"name": name} for name in names],
        },
        f"{base}/environments/release-signing": {
            "can_admins_bypass": admins_bypass,
            "protection_rules": [
                {
                    "type": "required_reviewers",
                    "reviewers": [{"type": "User"}] * reviewers,
                }
            ],
        },
        f"{base}/environments/release-signing/deployment-branch-policies": {
            "branch_policies": [{"name": name} for name in branches]
        },
        f"{base}/rules/branches/main": [
            {
                "type": "required_status_checks",
                "parameters": {
                    "required_status_checks": [
                        {"context": "check"},
                        {"context": "upgrade-drill"},
                    ]
                },
            },
            {"type": "deletion"},
            {"type": "non_fast_forward"},
        ],
    }


def _audit(tmp_path: Path, answers: JSONObject) -> subprocess.CompletedProcess[str]:
    """Run github-audit.sh with the stand-in answering ``answers``."""
    directory = tmp_path / "bin"
    directory.mkdir()
    (directory / "gh").write_text(GH, encoding="utf-8")
    (directory / "gh").chmod(0o755)
    for path, answer in answers.items():
        (directory / f"{path.replace('/', '_')}.json").write_text(
            json.dumps(answer), encoding="utf-8"
        )
    return process.result(
        AUDIT,
        REPOSITORY,
        env={**os.environ, "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}"},
    )


def test_a_repository_set_up_passes(tmp_path: Path) -> None:
    result = _audit(tmp_path, _settings())
    assert result.returncode == 0, result.stdout + result.stderr
    assert "FAIL" not in result.stdout
    assert "ok    published releases are immutable" in result.stdout


@pytest.mark.parametrize(
    ("answers", "finding"),
    [
        (_settings(reviewers=0), "release-signing runs without a reviewer's approval"),
        (
            _settings(admins_bypass=True),
            "release-signing's approval may be bypassed by administrators",
        ),
        (
            _settings(branches=("main", "bump/*", "*")),
            "release-signing deploys from '* bump/* main'",
        ),
        ({}, "no environment release-signing"),
    ],
    ids=["no reviewer", "administrators bypass", "any branch", "no environment"],
)
def test_a_repository_without_approval_fails(
    tmp_path: Path, answers: JSONObject, finding: str
) -> None:
    result = _audit(tmp_path, answers)
    assert result.returncode != 0
    assert f"FAIL  {finding}" in result.stdout


def test_a_main_that_does_not_wait_for_the_drill_fails(tmp_path: Path) -> None:
    answers = _settings()
    checks, *_ = answers[f"repos/{REPOSITORY}/rules/branches/main"]
    checks["parameters"]["required_status_checks"] = [{"context": "check"}]
    result = _audit(tmp_path, answers)
    assert result.returncode != 0
    assert "FAIL  main does not require upgrade-drill" in result.stdout


@pytest.mark.parametrize("rule", ["deletion", "non_fast_forward"])
def test_a_main_that_can_be_deleted_or_rewritten_fails(
    tmp_path: Path, rule: str
) -> None:
    answers = _settings()
    path = f"repos/{REPOSITORY}/rules/branches/main"
    answers[path] = [entry for entry in answers[path] if entry["type"] != rule]
    result = _audit(tmp_path, answers)
    assert result.returncode != 0
    assert f"FAIL  main's rules lack {rule}" in result.stdout


@pytest.mark.parametrize(
    "ruleset",
    [
        {},
        _tag_ruleset(enforcement="evaluate"),
        _tag_ruleset(include=("refs/tags/v*",)),
        _tag_ruleset(exclude=("refs/tags/r2026*",)),
        _tag_ruleset(rules=("deletion",)),
        _tag_ruleset(rules=("update",)),
        _tag_ruleset(bypass_actors=({"actor_id": 1, "actor_type": "RepositoryRole"},)),
    ],
    ids=[
        "none",
        "evaluated",
        "other tags",
        "an exclusion",
        "movable",
        "deletable",
        "bypassed",
    ],
)
def test_release_tags_that_can_move_fail(tmp_path: Path, ruleset: JSONObject) -> None:
    answers = {
        path: answer
        for path, answer in _settings().items()
        if not path.startswith(f"repos/{REPOSITORY}/rulesets")
    }
    result = _audit(tmp_path, answers | ruleset)
    assert result.returncode != 0
    assert (
        f"FAIL  no active tag ruleset keeps the release tags ({RELEASE_TAGS})"
        in result.stdout
    )


def test_a_ruleset_of_every_tag_keeps_the_release_tags(tmp_path: Path) -> None:
    result = _audit(tmp_path, _settings() | _tag_ruleset(include=("~ALL",)))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ok    the release tags (refs/tags/r*) can be neither moved" in result.stdout


def test_mutable_releases_fail(tmp_path: Path) -> None:
    result = _audit(tmp_path, _settings(immutable=False))
    assert result.returncode != 0
    assert "FAIL  published releases can still change" in result.stdout


def test_immutability_that_cannot_be_read_is_noted(tmp_path: Path) -> None:
    # A workflow's token cannot read the setting.
    answers = _settings()
    del answers[f"repos/{REPOSITORY}/immutable-releases"]
    result = _audit(tmp_path, answers)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "note  whether releases are immutable" in result.stdout


def test_a_bump_without_its_push_token_fails(tmp_path: Path) -> None:
    result = _audit(tmp_path, _settings(has_push=False))
    assert result.returncode != 0
    assert f"FAIL  no secret {PUSH_CREDENTIAL}" in result.stdout


def test_secrets_that_cannot_be_read_are_noted(tmp_path: Path) -> None:
    # A workflow's token reads neither the secret nor the list of
    # secrets.
    answers = {
        path: answer
        for path, answer in _settings().items()
        if not path.startswith(f"repos/{REPOSITORY}/actions/secrets")
    }
    result = _audit(tmp_path, answers)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"note  whether the secret {PUSH_CREDENTIAL} exists" in result.stdout
