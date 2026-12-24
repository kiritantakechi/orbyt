"""The scripts that make the boards' signed builds a release.

release-assemble.sh assembles them into the release's files, and
release-publish.sh hands those to gh, whose stand-in
(``orbyt_tests.model.github``) records what it was given and answers
for the branch the run publishes from.
"""

import json
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.model import process
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.github import REPOSITORY, Repository, install
from orbyt_tests.model.outputs import MANIFEST_FILE, RELEASE_FILE, Manifest, Release
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.trees import linked_copy

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Mapping, Sequence
    from pathlib import Path

ASSEMBLE = REPO_DIR / "scripts" / "release-assemble.sh"
PUBLISH = REPO_DIR / "scripts" / "release-publish.sh"
# The commit the published builds name, clean, and another one their
# branch moved to; the branches a run publishes from.
BUILT = "c" * 40
NEWER = "d" * 40
MAIN_REF = "refs/heads/main"
BUMP_REF = "refs/heads/bump/2026-12-14"


@dataclass(frozen=True, slots=True)
class Branch:
    """The branch a run publishes from.

    Its head, and how it compares with the commit built.
    """

    ref: str = MAIN_REF
    head: str = BUILT
    status: str = "ahead"
    files: tuple[Mapping[str, str], ...] = ()


# main, whose head is the commit built.
MAIN = Branch()


@dataclass(frozen=True, slots=True)
class Publisher:
    """A run that publishes: the release's files, and its gh."""

    release: Path
    gh: Path

    @property
    def info(self) -> Release:
        """What the assembled release says of itself."""
        return read_json(self.release / RELEASE_FILE, Release)

    @property
    def created(self) -> list[str] | None:
        """What gh was called with, None if it was not."""
        called = self.gh / "gh.args"
        if not called.exists():
            return None
        return called.read_text(encoding="utf-8").splitlines()

    @property
    def left(self) -> list[object]:
        """The ids of the releases that gh's repository holds."""
        described = (self.gh / "github.json").read_text(encoding="utf-8")
        return [release["id"] for release in json.loads(described)["releases"]]

    def _environment(self) -> dict[str, str]:
        """Return the run's environment, without that of CI's own."""
        return {
            name: value
            for name, value in os.environ.items()
            if not name.startswith("GITHUB_")
        }

    def assemble(
        self, signed: Path, *options: str, every_board: bool = False
    ) -> subprocess.CompletedProcess[str]:
        """Assemble the release of the boards built in ``signed``.

        ``every_board`` leaves ``--boards`` out, for the script's
        default, every board of the repository.
        """
        held = ",".join(sorted(path.name for path in signed.iterdir()))
        boards = () if every_board else ("--boards", held)
        return process.result(
            ASSEMBLE, signed, self.release, *boards, *options, env=self._environment()
        )

    def publish(
        self, branch: Branch = MAIN, releases: Sequence[Mapping[str, object]] = ()
    ) -> subprocess.CompletedProcess[str]:
        """Publish what was assembled, from ``branch``.

        ``releases`` are those the repository has already.
        """
        repository = Repository(
            heads={branch.ref.removeprefix("refs/heads/"): branch.head},
            releases=[dict(release) for release in releases],
        )
        repository.compared(BUILT, branch.head, branch.status, branch.files)
        install(self.gh, repository)
        environment = self._environment()
        path = f"{self.gh}{os.pathsep}{environment['PATH']}"
        return process.result(
            PUBLISH,
            self.release,
            env=environment
            | {"PATH": path, "GITHUB_REF": branch.ref, "GITHUB_REPOSITORY": REPOSITORY},
        )

    def run(
        self, signed: Path, branch: Branch = MAIN
    ) -> subprocess.CompletedProcess[str]:
        """Assemble the boards in ``signed`` and publish them.

        Return the result of the last script that ran.
        """
        result = self.assemble(signed)
        return result if result.returncode != 0 else self.publish(branch)


def built(signed: Path, target: Path, **fields: object) -> Path:
    """Copy the boards' signed builds in ``signed`` to ``target``.

    Their manifests are changed: each names the commit BUILT, clean, and
    ``fields`` as given.
    """
    linked_copy(signed, target)
    for manifest in target.glob(f"*/{MANIFEST_FILE}"):
        content = read_json(manifest, Manifest)
        write_json(manifest, content.model_copy(update={"commit": BUILT, **fields}))
    return target
