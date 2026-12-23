"""The changes build.yml runs for (scripts/lib/runs.sh)."""

import re

from orbyt_tests.model.shell import library
from orbyt_tests.model.workflows import Workflow


def _paths(event: str) -> list[str]:
    """Return the paths build.yml runs for on ``event``."""
    return list(Workflow.load("build").triggers[event]["paths"])


def _github_glob(pattern: str) -> re.Pattern[str]:
    """Return a GitHub filter pattern's regular expression.

    ``**`` crosses slashes, ``*`` does not.
    """
    parts = re.split(r"(\*\*/|\*\*|\*)", pattern)
    wildcards = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}
    return re.compile("".join(wildcards.get(part, re.escape(part)) for part in parts))


def _github_reads(patterns: list[str], path: str) -> bool:
    """Return whether GitHub runs a workflow for a change to ``path``.

    The workflow is filtered by ``patterns``.
    """
    runs = False
    for pattern in patterns:
        negated = pattern.startswith("!")
        if _github_glob(pattern.removeprefix("!")).fullmatch(path):
            runs = not negated
    return runs


def test_the_library_reads_the_workflow_s_paths() -> None:
    result = library("runs", "build_paths")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == _paths("push") == _paths("pull_request")


# Paths in and out of each pattern of the workflow's list.
SAMPLE_PATHS = (
    "scripts/build.sh",
    "tests/build/ci/test_workflows.py",
    "upstream.lock",
    "openspec/specs/build/ci/spec.md",
    "openspec/config.yaml",
    "docs/ci.md",
    "docs/patches.md",
    "docs/services.md",
    "docs/old/patches.md",
    "README.md",
    "feed/utils/orbyt-ab/README.md",
    "docsite/index.html",
    "openspec.lock",
)


def test_build_reads_answers_as_github_does() -> None:
    patterns = _paths("push")
    script = (
        'for path in "$@"; do if build_reads "$path"; then echo yes;'
        " else echo no; fi; done"
    )
    result = library("runs", script, *SAMPLE_PATHS)
    assert result.returncode == 0, result.stderr
    answers = dict(zip(SAMPLE_PATHS, result.stdout.split(), strict=True))
    assert answers == {
        path: "yes" if _github_reads(patterns, path) else "no" for path in SAMPLE_PATHS
    }
    assert {path for path, answer in answers.items() if answer == "no"} == {
        "openspec/specs/build/ci/spec.md",
        "openspec/config.yaml",
        "docs/ci.md",
        "docs/old/patches.md",
        "README.md",
        "feed/utils/orbyt-ab/README.md",
    }
