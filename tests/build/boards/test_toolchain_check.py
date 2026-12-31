"""build/boards: the tree's check of its toolchain's inputs."""

import contextlib
import os
import re
import shutil
import subprocess
import time
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    from pathlib import Path

CAPABILITY = "build/boards"
PATCHES = REPO_DIR / "patches" / "openwrt"
# The check of the toolchain's record of its inputs in
# toolchain/Makefile, which also checks the target's record of its
# toolchain: the rule and its recipe.
TOOLCHAIN_CHECK = re.compile(
    r"^  \$\(TOOLCHAIN_DIR\)/stamp/\.ver_check:.*\n(?:\t.*\n)+", re.MULTILINE
)
# The tree's toolchain inputs as the stand-in hashes them: a file
# holding the hash.
INPUTS = "1f2e3d4c\n"
# Makes started a millisecond apart check at once, as world's sub-makes
# do; the unpatched check deletes the toolchain in most rounds.
MAKES = 8
ROUNDS = 20


def _toolchain_check() -> str:
    """Return the toolchain check the patch series leaves in a Makefile.

    The last patch that changes the rule carries it as the series leaves
    it.
    """
    check = None
    for patch in sorted(PATCHES.glob("*.patch")):
        for diff in patch.read_text(encoding="utf-8").split("\ndiff --git ")[1:]:
            if not diff.startswith("a/toolchain/Makefile "):
                continue
            # The patched side of each hunk: its context and its added
            # lines.
            patched = "".join(
                f"{line[1:]}\n"
                for line in diff.splitlines()
                if line.startswith((" ", "+")) and not line.startswith("+++")
            )
            if rule := TOOLCHAIN_CHECK.search(patched):
                check = rule.group()
    if check is None:
        pytest.fail(
            "no patch in patches/openwrt carries the toolchain check"
            " of toolchain/Makefile"
        )
    return check


def _tree_to_check_toolchain(workdir: Path) -> Path:
    """Write a stand-in tree whose Makefile holds the series' check.

    The check is the toolchain check of the patch series.

    The make variable BOARD names the board whose build directories the
    check is for (none: the board-neutral configuration's), and
    TOOLCHAIN_DIR_NAME the toolchain's directory. The tree's toolchain
    inputs hash to the content of its file ``inputs``, INPUTS at first,
    and ``locked`` runs a recipe under a lock, as rules.mk's does.
    """
    tree = workdir / "openwrt"
    tree.mkdir()
    (tree / "inputs").write_text(INPUTS, encoding="utf-8")
    (tree / "Makefile").write_text(
        f"TOPDIR := {tree}\n"
        "TMP_DIR := $(TOPDIR)/tmp\n"
        "BUILD_DIR := $(TOPDIR)/build_dir/target$(if $(BOARD),_$(BOARD))\n"
        "STAGING_DIR := $(TOPDIR)/staging_dir/target$(if $(BOARD),_$(BOARD))\n"
        "TOOLCHAIN_DIR_NAME := toolchain\n"
        "TOOLCHAIN_DIR := $(TOPDIR)/staging_dir/$(TOOLCHAIN_DIR_NAME)\n"
        "BUILD_DIR_TOOLCHAIN := $(TOPDIR)/build_dir/$(TOOLCHAIN_DIR_NAME)\n"
        "toolchain_hash = $(shell cat $(TOPDIR)/inputs)\n"
        "toolchain_record = $(toolchain_hash)\n"
        "locked = flock $(TMP_DIR)/.$(strip $(2)).flock"
        " -c '$(subst ','\\'',$(1))'\n" + _toolchain_check(),
        encoding="utf-8",
    )
    return tree


def _check_make(
    tree: Path, board: str = "", toolchain: str = "toolchain", **variables: str
) -> list[str | Path]:
    """Return the make that checks the toolchain for ``board``'s build.

    The make gets ``variables``.
    Every variable the stand-in reads goes on the command line, where no
    variable of the environment, such as CI's BOARD, can stand in for
    it.
    """
    return [
        *(
            "make",
            "-s",
            "-C",
            tree,
            tree / "staging_dir" / toolchain / "stamp" / ".ver_check",
        ),
        *(f"{name}={value}" for name, value in variables.items()),
        *(f"BOARD={board}", f"TOOLCHAIN_DIR_NAME={toolchain}"),
    ]


def _check_toolchain(
    tree: Path, board: str = "", toolchain: str = "toolchain", **variables: str
) -> Path:
    """Check the toolchain as a top-level make does, for ``board``.

    The check is for ``board``'s build. The make gets ``variables`` too.
    Return the toolchain's record. Every make from the top level
    touches tmp/.build, and a record that stays is older than that.
    """
    record = tree / "staging_dir" / toolchain / "stamp" / ".ver_check"
    if record.exists():
        os.utime(record, (0, 0))
    (tree / "tmp").mkdir(exist_ok=True)
    (tree / "tmp" / ".build").touch()
    process.run(*_check_make(tree, board, toolchain, **variables))
    return record


def _build_target(tree: Path, board: str) -> None:
    """Mark ``board``'s build and staging directories as built."""
    for top in ("build_dir", "staging_dir"):
        built = tree / top / f"target_{board}" / "built"
        built.parent.mkdir(parents=True, exist_ok=True)
        built.touch()


def _is_target_built(tree: Path, board: str) -> bool:
    """Return whether ``board``'s build and staging dirs are built."""
    return all(
        (tree / top / f"target_{board}" / "built").exists()
        for top in ("build_dir", "staging_dir")
    )


@spec(
    CAPABILITY,
    "A toolchain kept while its inputs are the tree's",
    "Keep the toolchain in buildbot mode",
)
def test_buildbot_mode_keeps_the_toolchain(tmp_path: Path) -> None:
    tree = _tree_to_check_toolchain(tmp_path)
    # The toolchain as toolchain-build leaves it in the dev profile: its
    # compiler, and the record its make wrote.
    record = _check_toolchain(tree)
    compiler = record.parents[1] / "bin" / "gcc"
    compiler.parent.mkdir()
    compiler.touch()
    board = load_all()[0].id
    _check_toolchain(tree, board)
    _build_target(tree, board)
    # A board's build with the release profile, in buildbot mode.
    _check_toolchain(tree, board, CONFIG_BUILDBOT="y")
    assert compiler.exists()
    assert record.read_text(encoding="utf-8") == INPUTS
    assert _is_target_built(tree, board)


@spec(
    CAPABILITY,
    "A toolchain kept while its inputs are the tree's",
    "Keep each board's build with its toolchain",
)
def test_each_board_keeps_its_build_with_its_toolchain(tmp_path: Path) -> None:
    tree = _tree_to_check_toolchain(tmp_path)
    first, *others = [board.id for board in load_all()]
    # The board-neutral toolchain, then every board's build on it.
    _check_toolchain(tree)
    for board in (first, *others):
        _check_toolchain(tree, board)
        _build_target(tree, board)
    # The record names the toolchain alone, so a build in any profile
    # keeps it.
    _check_toolchain(tree, first)
    assert _is_target_built(tree, first)
    # A toolchain built anew for the board-neutral configuration leaves
    # every board's build alone until that board is built next.
    (tree / "inputs").write_text("5a6b7c8d\n", encoding="utf-8")
    _check_toolchain(tree)
    assert all(_is_target_built(tree, board) for board in (first, *others))
    _check_toolchain(tree, first)
    assert not _is_target_built(tree, first)
    assert all(_is_target_built(tree, board) for board in others)
    _build_target(tree, first)
    # So does one built anew for another board's build.
    (tree / "inputs").write_text("9e0f1a2b\n", encoding="utf-8")
    for board in others:
        _check_toolchain(tree, board)
        assert not _is_target_built(tree, board), board
        assert _is_target_built(tree, first), board
    # A toolchain in another directory, of another GCC version or C
    # library, takes a board's build anew too.
    _check_toolchain(tree, first, toolchain="toolchain-other")
    assert not _is_target_built(tree, first)


def _recorded_toolchain(tree: Path, inputs: str) -> tuple[Path, Path]:
    """Put a toolchain built from ``inputs`` into ``tree``.

    Return its compiler and record.

    The record is older than tmp/.build, as a record that names the
    tree's inputs stays after every make from the top level, which
    touches tmp/.build.
    """
    toolchain = tree / "staging_dir" / "toolchain"
    shutil.rmtree(toolchain, ignore_errors=True)
    compiler = toolchain / "bin" / "gcc"
    record = toolchain / "stamp" / ".ver_check"
    compiler.parent.mkdir(parents=True)
    compiler.touch()
    record.parent.mkdir()
    record.write_text(inputs, encoding="utf-8")
    os.utime(record, (0, 0))
    (tree / "tmp").mkdir(exist_ok=True)
    (tree / "tmp" / ".build").touch()
    return compiler, record


@spec(
    CAPABILITY,
    "A toolchain kept while its inputs are the tree's",
    "Check the version from parallel makes",
)
def test_parallel_makes_check_the_toolchain(tmp_path: Path) -> None:
    tree = _tree_to_check_toolchain(tmp_path)
    # The first make records the target's toolchain before world starts
    # the others.
    _check_toolchain(tree)
    for _ in range(ROUNDS):
        compiler, record = _recorded_toolchain(tree, INPUTS)
        with contextlib.ExitStack() as stack:
            makes: list[subprocess.Popen[str]] = []
            try:
                for _ in range(MAKES):
                    makes.append(
                        stack.enter_context(
                            subprocess.Popen(
                                _check_make(tree),
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE,
                                encoding="utf-8",
                            )
                        )
                    )
                    time.sleep(0.001)
                for make in makes:
                    _, errors = make.communicate()
                    assert make.returncode == 0, errors
            finally:
                for make in makes:
                    if make.poll() is None:
                        make.kill()
                        make.wait()
        assert compiler.exists()
        assert record.read_text(encoding="utf-8") == INPUTS
    # A toolchain recorded from other inputs is still deleted, and
    # recorded anew.
    compiler, record = _recorded_toolchain(tree, "0000000\n")
    process.run(*_check_make(tree))
    assert not compiler.exists()
    assert record.read_text(encoding="utf-8") == INPUTS
