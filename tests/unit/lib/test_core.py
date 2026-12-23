"""The core every script loads (scripts/lib/core.sh)."""

import hashlib
from pathlib import Path

from orbyt_tests.model import process
from orbyt_tests.model.shell import CORE, clean_environment, library


def test_a_scratch_directory_goes_with_its_shell(tmp_path: Path) -> None:
    # The directory is made in $TMPDIR, the command runs before it goes,
    # and an interrupt ends the shell rather than leaving it to go on
    # without its directory.
    command = (
        'scratch_dir orbyt-test "echo left > $1/left"; echo "${scratch}"; '
        'touch "${scratch}/file"; kill -INT $$; echo "went on"'
    )
    result = library(
        "", command, str(tmp_path), env=clean_environment(TMPDIR=str(tmp_path))
    )
    assert result.returncode == 130, result.stderr
    scratch = Path(result.stdout.splitlines()[0])
    assert scratch.parent == tmp_path
    assert scratch.name.startswith("orbyt-test.")
    assert not scratch.exists()
    assert "went on" not in result.stdout
    assert (tmp_path / "left").read_text(encoding="utf-8") == "left\n"


def test_a_scratch_directory_is_on_the_work_volume(tmp_path: Path) -> None:
    # The VM's /tmp is memory: with a work directory, its tmp/ holds the
    # files, and a subshell's directory is its own.
    workdir = tmp_path / "work"
    workdir.mkdir()
    command = (
        'scratch_dir outer; ( scratch_dir inner; echo "${scratch}" ); '
        '[ -d "${scratch}" ] && echo "${scratch}"'
    )
    result = library("", command, env=clean_environment(ORBYT_WORKDIR=str(workdir)))
    assert result.returncode == 0, result.stderr
    inner, outer = (Path(line) for line in result.stdout.splitlines())
    assert inner.parent == outer.parent == workdir / "tmp"
    assert not inner.exists()
    assert not outer.exists()


def test_a_script_s_usage_is_its_header_s(tmp_path: Path) -> None:
    script = tmp_path / "scripts" / "image-probe.sh"
    script.parent.mkdir()
    (script.parent / "lib").symlink_to(CORE.parent)
    script.write_text(
        "#!/bin/sh\n"
        "# image-probe: a script that takes a board.\n"
        "# Usage: scripts/image-probe.sh <board> [--deep]   (runs anywhere)\n"
        "set -eu\n"
        '. "$(dirname -- "$0")/lib/core.sh"\n'
        "usage\n",
        encoding="utf-8",
    )
    result = process.result("sh", script)
    assert result.returncode == 1
    assert result.stderr == "error: usage: image-probe <board> [--deep]\n"


def test_a_checksum_is_of_the_standard_input() -> None:
    result = library("", 'printf %s "$1" | sha256', "probe")
    assert result.stdout == f"{hashlib.sha256(b'probe').hexdigest()}\n"
