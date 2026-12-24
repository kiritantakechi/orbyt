"""The compiler caches (scripts/lib/cache.sh)."""

import os
import shutil
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.shell import clean_environment, library

if TYPE_CHECKING:
    from pathlib import Path


def test_trim_keeps_what_the_build_used(tmp_path: Path) -> None:
    # The caches refresh an entry's time when they use it: sccache on
    # every hit, Go only an entry more than an hour old. What a build
    # begun at `start` used is newer than `start` in sccache's cache,
    # and than the hour before it in Go's.
    start = 1_700_000_000
    tree = tmp_path / "openwrt"
    entries = {
        "tmp/go-build/aa/used": start - 1800,
        "tmp/go-build/aa/unused": start - 3600,
        "tmp/go-build/bb/new": start + 60,
        ".sccache/a/used": start + 60,
        ".sccache/a/unused": start,
    }
    for name, mtime in entries.items():
        entry = tree / name
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(name, encoding="utf-8")
        os.utime(entry, (mtime, mtime))
    (tree / ".config").touch()

    def kept(**env: str) -> set[str]:
        trim = 'compiler_cache_trim "$1" "$2"'
        result = library(
            "cache", trim, str(tree), str(start), env=clean_environment(**env)
        )
        assert result.returncode == 0, result.stderr
        return {
            path.relative_to(tree).as_posix()
            for path in tree.rglob("*")
            if path.is_file()
        }

    # Only CI asks for it.
    assert kept() == {".config", *entries}
    assert kept(ORBYT_COMPILER_CACHE_TRIM="1") == {
        ".config",
        "tmp/go-build/aa/used",
        "tmp/go-build/bb/new",
        ".sccache/a/used",
    }


def test_go_cache_counts_what_go_compiled(tmp_path: Path) -> None:
    # Go writes an action entry, its creation time inside, only for an
    # action it ran; a hit refreshes an old entry's file time alone.
    start = 1_700_000_000
    tree = tmp_path / "openwrt"
    cache = tree / "tmp" / "go-build"
    entries = (
        ("aa", "11", 10, start - 86_400, b"compiled"),  # a hit
        ("bb", "22", 10, start + 60, b"compiled"),  # compiled anew
        ("cc", "e3", 0, start + 60, None),  # an action with no output
        ("dd", "44", 514, start + 60, b"go index v2 ..."),  # sources unpacked anew
    )
    for action, output, size, created, data in entries:
        action_id, output_id = action * 32, output * 32
        entry = cache / action / f"{action_id}-a"
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(
            f"v1 {action_id} {output_id} {size:20d} {created * 10**9:20d}\n",
            encoding="utf-8",
        )
        if data is not None:
            (cache / output).mkdir(exist_ok=True)
            (cache / output / f"{output_id}-d").write_bytes(data)
    for path in cache.rglob("*-[ad]"):
        os.utime(path, (start + 120, start + 120))
    result = library("cache", 'go_cache_compiled "$1" "$2"', str(tree), str(start))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1"


def _bin(tmp_path: Path, *tools: str) -> str:
    """Return a PATH of ``tools`` alone, linked into ``tmp_path``."""
    directory = tmp_path / "bin"
    directory.mkdir()
    for tool in tools:
        found = shutil.which(tool)
        assert found is not None, tool
        (directory / tool).symlink_to(found)
    return str(directory)


@pytest.mark.parametrize(
    ("option", "command"),
    [("CONFIG_CCACHE", "ccache_run"), ("CONFIG_RUST_SCCACHE", "sccache_run")],
)
def test_a_selected_compiler_cache_that_is_missing_fails(
    option: str, command: str, tmp_path: Path
) -> None:
    tree = tmp_path / "openwrt"
    tree.mkdir()
    (tree / ".config").write_text("", encoding="utf-8")
    env = clean_environment(PATH=_bin(tmp_path, "sh", "dirname", "grep"))
    run = f'{command} "$1" --version'
    result = library("cache", run, str(tree), env=env)
    assert (result.returncode, result.stdout) == (0, ""), result.stderr
    (tree / ".config").write_text(f"{option}=y\n", encoding="utf-8")
    result = library("cache", run, str(tree), env=env)
    assert result.returncode != 0
    assert "the configuration selects" in result.stderr


def test_a_first_build_starts_without_its_compiler_caches(tmp_path: Path) -> None:
    # ccache and sccache are tools of the tree, which its first build
    # builds.
    tree = tmp_path / "openwrt"
    tree.mkdir()
    (tree / ".config").write_text(
        "CONFIG_CCACHE=y\nCONFIG_RUST_SCCACHE=y\n", encoding="utf-8"
    )
    result = library("cache", 'compiler_cache_start "$1"', str(tree))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().isdigit()
