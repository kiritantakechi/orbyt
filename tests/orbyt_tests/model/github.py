"""Run a CI script against a stand-in gh, with a repository as data.

The stand-in (``orbyt_tests.model.fake_gh``) answers for the
repository as GitHub's API would; a test reads what the script left of
it afterwards. A registry, a directory, gets a stand-in oras
(``orbyt_tests.model.fake_oras``) beside it.
"""

import json
import os
import shlex
import sys
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING

from orbyt_tests.model import process
from orbyt_tests.model.repository import SCRIPTS_DIR

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Mapping, Sequence
    from pathlib import Path

REPOSITORY = "owner/repository"
MAIN = "refs/heads/main"
# The commit a run is of, unless a test names another, and every
# branch's head unless the repository names another.
HEAD = "a" * 40
# The stand-in gh, which keeps the repository in github.json beside
# itself, and the stand-in oras.
FAKE_GH = "orbyt_tests.model.fake_gh"
FAKE_ORAS = "orbyt_tests.model.fake_oras"


# Tests populate branches, caches, runs and comparisons incrementally.
@dataclass(slots=True)
class Repository:
    """Simulated GitHub repository state for ``fake_gh``."""

    branches: list[str] = field(default_factory=lambda: ["main"])
    # How each branch compares with main, as the compare API's status
    # names it.
    compare: dict[str, str] = field(default_factory=dict)
    # Each pull request's state by its number: open or closed.
    pulls: dict[str, str] = field(default_factory=dict)
    # Each branch's head commit, by its name; HEAD for a branch it does
    # not name.
    heads: dict[str, str] = field(default_factory=dict)
    # The heads of the pull requests merged from each branch, by its
    # name: a branch merged by rebase or squash is diverged from main.
    merged: dict[str, list[str]] = field(default_factory=dict)
    # How two commits compare, by the compare API's path for them
    # (compared): its status and the files between them.
    changes: dict[str, dict[str, object]] = field(default_factory=dict)
    caches: list[dict[str, object]] = field(default_factory=list)
    # The build workflow's runs and the releases, as the API lists them;
    # a run's jobs are in it.
    runs: list[dict[str, object]] = field(default_factory=list)
    releases: list[dict[str, object]] = field(default_factory=list)
    # The SHA-256 of each file a run of the build workflow on main
    # attested.
    attested: list[str] = field(default_factory=list)

    def cache(self, ref: str, key: str, size: int = 0) -> None:
        """Add the newest cache of ``ref`` under ``key``."""
        self.caches.append(
            {"id": len(self.caches) + 1, "ref": ref, "key": key, "size": size}
        )

    def compared(
        self, base: str, head: str, status: str, files: Sequence[Mapping[str, str]]
    ) -> None:
        """Have the compare API find ``head`` ``status`` of ``base``.

        ``files`` are the files between them.
        """
        path = f"repos/{REPOSITORY}/compare/{base}...{head}"
        self.changes[path] = {"status": status, "files": list(files)}


def install(directory: Path, repository: Repository) -> Path:
    """Put the stand-in gh into ``directory``; return it.

    It answers for ``repository``.
    """
    directory.mkdir(exist_ok=True)
    described = directory / "github.json"
    command = shlex.join([sys.executable, "-I", "-m", FAKE_GH, str(described)])
    (directory / "gh").write_text(f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8")
    (directory / "gh").chmod(0o755)
    described.write_text(
        json.dumps({"repository": REPOSITORY, "head": HEAD, **asdict(repository)}),
        encoding="utf-8",
    )
    return directory


def install_oras(directory: Path, registry: Path) -> None:
    """Put the stand-in oras into ``directory``.

    It answers for ``registry``.
    """
    registry.mkdir(exist_ok=True)
    command = shlex.join([sys.executable, "-I", "-m", FAKE_ORAS, str(registry)])
    (directory / "oras").write_text(
        f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8"
    )
    (directory / "oras").chmod(0o755)


def run_script(
    workdir: Path,
    repository: Repository,
    script: str,
    *args: str,
    ref: str,
    registry: Path | None = None,
    **env: str,
) -> tuple[subprocess.CompletedProcess[str], list[tuple[str, str]]]:
    """Run ``script`` of scripts/ on ``ref`` against ``repository``.

    With ``registry``, oras answers for it. The run is of the commit
    HEAD, unless ``env`` names another (GITHUB_SHA). Return its result
    and the caches it left, as (ref, key) pairs.
    """
    directory = install(workdir / "bin", repository)
    if registry is not None:
        install_oras(directory, registry)
    described = directory / "github.json"
    result = process.result(
        SCRIPTS_DIR / script,
        *args,
        env={
            **os.environ,
            "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}",
            "GH_REPO": REPOSITORY,
            "GITHUB_REF": ref,
            "GITHUB_SHA": HEAD,
            **env,
        },
    )
    caches = json.loads(described.read_text(encoding="utf-8"))["caches"]
    return result, [(str(cache["ref"]), str(cache["key"])) for cache in caches]
