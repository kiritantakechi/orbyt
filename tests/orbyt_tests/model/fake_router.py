"""A stand-in for the router whose Pods orbyt-containers runs.

It is a directory. orbyt-containers runs as it is, in a copy whose paths
lead below the stand-in's root and whose waits are short; what
tests/fixtures/router holds is the rest: files as the image has them,
and commands in the place of its own. ``BROKEN``, in the place of an
image, is what the router would not run with.
"""

import os
import re
import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR, TESTS_DIR

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

# As the files of the stand-in say it.
BROKEN = "broken"
FILES = TESTS_DIR / "fixtures" / "router"
# The Pods' declarations.
PODS = "mnt/data/containers/pods"
DIRECTORIES = ("mnt/data", "pods", "var/lock")
# A path of the router's in a script: below a directory of its root.
ROUTER_PATH = re.compile(r"(?<![\w.})])/(?=(?:etc|lib|mnt|tmp|usr|var)/)")
# The containers' program, in the repository and on the router.
CONTAINERS = REPO_DIR / "feed/utils/orbyt-containers/files/usr/sbin/orbyt-containers"
CONTAINERS_PROGRAM = "usr/sbin/orbyt-containers"
# What the program's copy says in place of its own, besides the paths:
# its waits.
REPLACED = frozendict({'sleep "${pause}"': "sleep 0.1"})


@dataclass(frozen=True, slots=True)
class FakeRouter:
    """A router, in ``root``."""

    root: Path

    @classmethod
    def create(cls, directory: Path) -> Self:
        """Make in ``directory`` a router that has no Pod yet."""
        router = cls(directory / "router")
        shutil.copytree(FILES, router.root)
        for name in DIRECTORIES:
            (router.root / name).mkdir(parents=True)
        router._copy_program()
        return router

    def _copy_program(self) -> None:
        """Copy the containers' program, for this router."""
        program = self.root / CONTAINERS_PROGRAM
        program.parent.mkdir(parents=True)
        shutil.copy(CONTAINERS, program)
        text = ROUTER_PATH.sub(f"{self.root}/", program.read_text(encoding="utf-8"))
        for ours, replacement in REPLACED.items():
            if ours not in text:
                msg = f"{CONTAINERS.name} does not say {ours}"
                raise LookupError(msg)
            text = text.replace(ours, replacement)
        program.write_text(text, encoding="utf-8")

    def environment(self, base: Mapping[str, str] = os.environ) -> dict[str, str]:
        """Return ``base`` with the router's commands ahead of its."""
        path = [self.root / "bin", self.root / "usr/sbin", base["PATH"]]
        return {
            **base,
            "PATH": os.pathsep.join(map(str, path)),
            "ROUTER": str(self.root),
        }

    def write(self, name: str, text: str) -> None:
        """Write the router's file ``name``, relative to its root."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, name: str) -> str:
        """Return what the router's file ``name`` holds."""
        return (self.root / name).read_text(encoding="utf-8")

    def names(self, directory: str) -> list[str]:
        """Return the names in ``directory``, none if it is missing."""
        path = self.root / directory
        return sorted(entry.name for entry in path.iterdir()) if path.is_dir() else []

    def hold(self) -> None:
        """Have the next check of a model, reload or Pod wait."""
        self.write("hold", "")

    def wait_held(self) -> None:
        """Wait until what ``hold`` was for has come."""
        until((self.root / "held").exists, what="held command", timeout=30, every=0.02)

    def release(self) -> None:
        """Let what ``hold`` holds go on."""
        (self.root / "hold").unlink()
        (self.root / "held").unlink(missing_ok=True)
