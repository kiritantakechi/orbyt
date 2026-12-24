"""orbyt-sync against the stand-in for GitHub's releases.

The session's signed build, assembled once, stands for every release: it
is published under a new tag for each in the stand-in's repository
orbyt/sync, where the router's orbyt-sync is pointed.
"""

import itertools
import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self

import pytest

from orbyt_tests.device.storage import MOUNT
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.outputs import RELEASE_FILE, Manifest, Release, Stamp
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR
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

ASSEMBLE = REPO_DIR / "scripts" / "release-assemble.sh"
REPOSITORY = "orbyt/sync"
LOCAL = f"{MOUNT}/repo"
# The upgrade image, in a build and in a release.
UPGRADE = "targets/*-sysupgrade.tar.gz"
TIMEOUT = 900
# What the router logged around a failed sync: its fetch goes through
# the proxy, which can refuse it.
LOG = f"logread | grep -E 'orbyt-sync|{BACKEND.name}' | tail -n 40"


@dataclass(frozen=True, slots=True)
class Releases:
    """The stand-in's repository, and the router that syncs it."""

    online: Online
    assembled: Path
    root: Path
    runs: Iterator[int] = field(default_factory=lambda: itertools.count(1))

    @classmethod
    @contextmanager
    def serve(
        cls, online: Online, board: Board, signed_boards: Path, directory: Path
    ) -> Generator[Self]:
        """Assemble the signed build, and have the router sync it.

        orbyt-sync points to the stand-in, which is emptied afterwards.
        """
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
        yield cls(online, assembled, root)
        shutil.rmtree(root / REPOSITORY, ignore_errors=True)

    @property
    def router(self) -> Router:
        """The router that syncs."""
        return self.online.router

    def publish(self, release: Path | None = None, *, prerelease: bool = False) -> str:
        """Publish the build (or ``release``) as a new release.

        It is the newest release now. Return its tag.
        """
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
        """Return a copy of the build signed as ``release``.

        With None, its manifest names no release.
        """
        copy = linked_copy(self.assembled, target)
        (manifest,) = copy.glob("*-manifest.json")
        content = read_json(manifest, Manifest)
        write_json(manifest, content.model_copy(update={"release": release}))
        keys.sign_file(manifest)
        return copy

    def downloads(self, tag: str) -> list[str]:
        """Return the assets of release ``tag`` that were fetched."""
        return releases.downloads(self.root, REPOSITORY, tag)

    @contextmanager
    def candidates(self) -> Generator[None]:
        """Have the router ask for candidates too, for the context."""
        self.router.uci("set orbyt-sync.main.channel=candidate", "orbyt-sync")
        try:
            yield
        finally:
            self.router.uci("set orbyt-sync.main.channel=stable", "orbyt-sync")

    def sync(self) -> tuple[bool, str]:
        """Run orbyt-sync; return whether it succeeded and what it said.

        A failed sync's text ends with what the router logged around it.
        """
        output = self.router.run(
            "orbyt-sync 2>&1; echo $?", timeout=TIMEOUT
        ).splitlines()
        ok, said = output[-1] == "0", "\n".join(output[:-1])
        if not ok:
            said += f"\n--- the router's log ---\n{self.router.run(LOG)}"
        return ok, said

    def settled(self) -> None:
        """Wait for what the data disk's mount set off to end.

        The mount restarts the proxy onto the disk and starts a sync of
        its own, through procd's triggers, which may run after the mount
        shows: another sync during the restart loses its datapath
        halfway (run 48290797563), and one after the mount's own waits
        for its lock.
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
