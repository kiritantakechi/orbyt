"""release/upstream-bump: a patch the new upstream refuses is named."""

import os
import re
import shutil
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.model import git, process, upstreams
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable
    from pathlib import Path

CAPABILITY = "release/upstream-bump"
BBR_PATCH = "patches/openwrt/0061-kernel-add-TCP-BBRv3-as-its-own-module-tcp_bbr3.patch"


def _preimage(patch: Path, root: Path) -> None:
    """Write under ``root`` the files ``patch`` changes, as it expects.

    A file holds the context and removed lines of its hunks, in order:
    enough for ``git apply`` to find every hunk.
    """
    for diff in re.split(r"(?m)^diff --git ", patch.read_text(encoding="utf-8"))[1:]:
        old = re.search(r"(?m)^--- a/(.+)$", diff)
        if old is None:
            continue  # a file the patch adds
        lines: list[str] = []
        hunk = False
        for line in diff.splitlines():
            hunk = hunk or line.startswith("@@")
            if hunk and line[:1] in ("", " ", "-"):
                lines.append(line[1:])
        target = root / old.group(1)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def _patch_step(
    tmp_path: Path, change: Callable[[Path], object]
) -> subprocess.CompletedProcess[str]:
    """Run the patch step on an openwrt commit that ``change`` made.

    ``change`` changes the openwrt repository's tree, which is then
    committed; a copy of this repository's scripts, with the BBRv3 patch
    alone in the openwrt series, pins that commit.
    """
    upstreams.make(tmp_path, commits=1)
    openwrt = tmp_path / "openwrt"
    change(openwrt)
    git.run(openwrt, "add", ".")
    git.run(openwrt, "commit", "-q", "-m", "upstream's change")
    repository = tmp_path / "repository"
    shutil.copytree(REPO_DIR / "scripts", repository / "scripts")
    (repository / BBR_PATCH).parent.mkdir(parents=True)
    shutil.copy(REPO_DIR / BBR_PATCH, repository / BBR_PATCH)
    heads = {
        name: git.run(tmp_path / name, "rev-parse", "HEAD") for name in upstreams.NAMES
    }
    upstreams.write_lock(tmp_path, repository / "upstream.lock", heads)
    # A tree as fetch leaves it: the pinned commit checked out.
    work = tmp_path / "work"
    tree = work / "openwrt"
    git.run(tmp_path, "clone", "-q", str(openwrt), str(tree))
    git.run(tree, "checkout", "-q", "--detach", heads["openwrt"])
    (tree / "feeds.conf").touch()
    return process.result(
        repository / "scripts" / "patch.sh",
        env={**os.environ, **git.IDENTITY, "ORBYT_WORKDIR": str(work)},
    )


@spec(CAPABILITY, "Fail clearly when patches do not apply", "BBRv3 patch conflict")
def test_a_patch_that_does_not_apply_is_named(tmp_path: Path) -> None:
    def own_bbr(openwrt: Path) -> None:
        # openwrt has a file of its own where our BBR patch adds one.
        _preimage(REPO_DIR / BBR_PATCH, openwrt)
        added = re.search(
            r"(?m)^--- /dev/null\n\+\+\+ b/(.+)$",
            (REPO_DIR / BBR_PATCH).read_text(encoding="utf-8"),
        )
        assert added is not None
        taken = openwrt / added.group(1)
        taken.parent.mkdir(parents=True, exist_ok=True)
        taken.write_text("upstream's own\n", encoding="utf-8")

    result = _patch_step(tmp_path, own_bbr)
    assert result.returncode != 0
    assert f"patch does not apply: {BBR_PATCH}" in result.stderr
    assert "upstream has its change" not in result.stderr


@spec(
    CAPABILITY,
    "Fail clearly when patches do not apply",
    "Upstream made a patch's change",
)
def test_a_patch_upstream_made_is_named_as_such(tmp_path: Path) -> None:
    def our_bbr(openwrt: Path) -> None:
        # openwrt took our BBR patch as it is.
        _preimage(REPO_DIR / BBR_PATCH, openwrt)
        git.run(openwrt, "apply", "--whitespace=nowarn", str(REPO_DIR / BBR_PATCH))

    result = _patch_step(tmp_path, our_bbr)
    assert result.returncode != 0
    assert (
        f"patch does not apply: {BBR_PATCH}: upstream has its change" in result.stderr
    )
