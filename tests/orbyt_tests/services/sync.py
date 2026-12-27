"""orbyt-sync against the stand-in for GitHub's releases.

The session's signed build, assembled once, stands for every release: it
is published under a new tag for each in the stand-in's repository
orbyt/sync, where the router's orbyt-sync is pointed.
"""

import itertools
import shutil
import subprocess
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self

import pytest

from orbyt_tests.device.storage import MOUNT
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.outputs import RELEASE_FILE, Manifest, Release, Stamp
from orbyt_tests.model.poll import until
from orbyt_tests.model.publishing import ASSEMBLE
from orbyt_tests.model.trees import linked_copy
from orbyt_tests.sandbox import releases
from orbyt_tests.sandbox.internet import RELEASES
from orbyt_tests.services.proxy import BACKEND, proxy_on

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.boards import Board
    from orbyt_tests.model.keys import Keys
    from orbyt_tests.services.online import Online

REPOSITORY = "orbyt/sync"
LOCAL = f"{MOUNT}/repo"
# Glob matching the sysupgrade archive inside a build or release.
UPGRADE = "targets/*-sysupgrade.tar.gz"
TIMEOUT = 900
# Syslog excerpt captured when a proxied orbyt-sync run fails.
LOG = f"logread | grep -E 'orbyt-sync|{BACKEND.name}' | tail -n 40"


@dataclass(frozen=True, slots=True)
class Releases:
    """Release repository on the stand-in and the syncing router."""

    online: Online
    assembled: Path
    root: Path
    runs: Iterator[int] = field(
        default_factory=lambda: threading.serialize_iterator(itertools.count(1))
    )

    @classmethod
    @contextmanager
    def serve(
        cls, online: Online, board: Board, signed_boards: Path, directory: Path
    ) -> Generator[Self]:
        """Assemble ``signed_boards`` and point ``orbyt-sync`` at it."""
        assembled = directory / "release"
        subprocess.run(
            [ASSEMBLE, signed_boards, assembled, "--boards", board.id],
            check=True,
            capture_output=True,
        )
        online.router.uci(
            f"set orbyt-sync.main.api=https://{RELEASES[0]}\n"
            f"set orbyt-sync.main.repository={REPOSITORY}",
            "orbyt-sync",
        )
        root = online.network.layout.releases
        try:
            yield cls(online, assembled, root)
        finally:
            shutil.rmtree(root / REPOSITORY, ignore_errors=True)

    @property
    def router(self) -> Router:
        """Return the router under test."""
        return self.online.router

    def publish(self, release: Path | None = None, *, prerelease: bool = False) -> str:
        """Publish ``release`` (or ``assembled``) under a fresh tag."""
        release = release or self.assembled
        tag = read_json(release / RELEASE_FILE, Release).tag
        return releases.publish(
            self.root,
            REPOSITORY,
            release,
            tag=f"{tag.rsplit('-', 1)[0]}-{next(self.runs)}",
            prerelease=prerelease,
        )

    def signed_as(self, release: Stamp | None, keys: Keys, target: Path) -> Path:
        """Return a copy of ``assembled`` re-signed with ``release``."""
        copy = linked_copy(self.assembled, target)
        (manifest,) = copy.glob("*-manifest.json")
        content = read_json(manifest, Manifest)
        write_json(manifest, content.model_copy(update={"release": release}))
        keys.sign_file(manifest)
        return copy

    def downloads(self, tag: str) -> list[str]:
        """Return downloaded asset filenames recorded for ``tag``."""
        return releases.downloads(self.root, REPOSITORY, tag)

    @contextmanager
    def candidates(self) -> Generator[None]:
        """Select the ``candidate`` channel inside the block."""
        self.router.uci("set orbyt-sync.main.channel=candidate", "orbyt-sync")
        try:
            yield
        finally:
            self.router.uci("set orbyt-sync.main.channel=stable", "orbyt-sync")

    def sync(self) -> tuple[bool, str]:
        """Run ``orbyt-sync`` and return ``(ok, combined_output)``."""
        output = self.router.run(
            "orbyt-sync 2>&1; echo $?", timeout=TIMEOUT
        ).splitlines()
        ok, said = output[-1] == "0", "\n".join(output[:-1])
        if not ok:
            said += f"\n--- the router's log ---\n{self.router.run(LOG)}"
        return ok, said

    def settled(self) -> None:
        """Wait for data-disk mount triggers and auto-sync to finish.

        Mounting the data disk asynchronously restarts the proxy backend
        onto persistent storage and triggers an initial ``orbyt-sync``;
        waiting avoids datapath interruptions or lock contention.
        """
        proxy_on(self.router, "data disk")
        until(
            lambda: (
                not self.router.trigger_commands()
                and not self.router.pids("orbyt-sync")
            ),
            timeout=TIMEOUT,
            what="the mount's sync done",
        )

    def current(self) -> str | None:
        """Return the tag of the current release, or None."""
        target = self.router.run(f"readlink {LOCAL}/current || true")
        return target.removeprefix("releases/") or None

    def kept(self) -> list[str]:
        """Return the tags of the releases on the data disk.

        The latest current one comes first.
        """
        return self.router.run(f"ls -1t {LOCAL}/releases").split()

    def take(self, release: Path | None = None) -> str:
        """Publish the build (or ``release``) and sync it.

        Return its tag. A sync that does not make it current fails the
        test.
        """
        tag = self.publish(release)
        ok, said = self.sync()
        if not ok or self.current() != tag:
            pytest.fail(f"{tag} did not become current: {said}")
        return tag

    def synced(self) -> str:
        """Return the current release, syncing one if there is none."""
        return self.current() or self.take()

    def refuse(self, release: Path) -> tuple[str, str]:
        """Publish ``release``, which a sync refuses.

        Return its tag and what the sync said. A sync that takes it, or
        anything of it, fails the test: the current release stays.
        """
        previous = self.synced()
        tag = self.publish(release)
        ok, said = self.sync()
        if ok or self.current() != previous or tag in self.kept():
            pytest.fail(f"{tag} was not refused: {said}")
        return tag, said
