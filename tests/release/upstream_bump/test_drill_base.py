"""release/upstream-bump: the image a board's drill starts from."""

import hashlib
import json
import os
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.builds import read_manifest
from orbyt_tests.model.data import write_json
from orbyt_tests.model.outputs import MANIFEST_FILE, Manifest
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

    from orbyt_tests.model.boards import Board

CAPABILITY = "release/upstream-bump"
DRILL_BASE = REPO_DIR / "scripts" / "drill-base.sh"
# A stand-in for gh: the latest release is latest.json beside it, or
# GitHub's error in latest.error, and the release's assets are the files
# in assets/.
GH = """#!/bin/sh
here=$(dirname "$0")
case "$1" in
    api)
        [ -f "$here/latest.json" ] && exec cat "$here/latest.json"
        cat "$here/latest.error" >&2
        exit 1
        ;;
    release)
        shift 3
        while [ "$#" -gt 0 ]; do
            case "$1" in
                --pattern) pattern=$2 ;;
                --dir) dir=$2 ;;
            esac
            shift 2
        done
        found=
        for asset in "$here"/assets/$pattern; do
            [ -e "$asset" ] && cp "$asset" "$dir/" && found=1
        done
        [ -n "$found" ] || { echo "no assets match the file pattern" >&2; exit 1; }
        ;;
esac
"""
NOT_FOUND = "gh: Not Found (HTTP 404)"
# The CI runs of the stand-in builds: the released one, and this one.
RELEASED = "37000000001-1"
THIS_BUILD = "37000000002-1"
TAG = "r20260930-23fd10a-7"


def _factory(board: Board, *, suffix: str = "") -> str:
    return f"orbyt-rockchip-armv8-{board.device}{suffix}-erofs-factory.img.gz"


def _manifest(board: Board, run: str, files: dict[str, str]) -> Manifest:
    """Return the manifest of a build of ``board`` by CI run ``run``.

    It lists ``files``.
    """
    return Manifest.model_validate(
        {
            "board": board.id,
            "device": board.device,
            "run": run,
            "profile": "ci",
            "build": board.id,
            "cflags": "-O3",
            "kernel_cflags": "-O2",
            "toolchain_cflags": "-O3",
            "upstream_lock_sha256": "0" * 64,
            "patches_sha256": "0" * 64,
            "commit": "0" * 40,
            "commit_date": "2026-12-14",
            "openwrt_head": "0" * 40,
            "kernel_version": "",
            "vermagic": "",
            "files": files,
        }
    )


def _drill_base(
    root: Path, board: Board, latest: str | None, error: str = NOT_FOUND
) -> subprocess.CompletedProcess[str]:
    """Run drill-base.sh for ``board`` in ``root``.

    It runs beside this build's stand-in outputs.

    ``latest`` is the latest release's tag, with its assets in
    ``root/gh/assets``, or None when GitHub answers the lookup with
    ``error``: by default, that there is no stable release.
    """
    ci = root / "work" / "out" / board.id / "ci"
    (ci / "targets").mkdir(parents=True)
    write_json(ci / MANIFEST_FILE, _manifest(board, THIS_BUILD, {}))
    (ci / "targets" / _factory(board)).write_bytes(b"this build's factory image")
    (ci / "u-boot-qemu.bin").write_bytes(b"this build's emulator firmware")
    gh = root / "gh"
    (gh / "assets").mkdir(parents=True, exist_ok=True)
    (gh / "gh").write_text(GH, encoding="utf-8")
    (gh / "gh").chmod(0o755)
    if latest is None:
        (gh / "latest.error").write_text(error, encoding="utf-8")
    else:
        assets = [{"name": path.name} for path in sorted((gh / "assets").iterdir())]
        (gh / "latest.json").write_text(
            json.dumps({"tag_name": latest, "assets": assets}), encoding="utf-8"
        )
    return process.result(
        DRILL_BASE,
        board.id,
        env={
            **os.environ,
            "PATH": f"{gh}{os.pathsep}{os.environ['PATH']}",
            "ORBYT_WORKDIR": str(root / "work"),
        },
    )


def _release(
    root: Path, board: Board, image: bytes, *, listed: bytes | None = None
) -> None:
    """Put the board's set in the stand-in's release.

    The set is its manifest and factory image.

    The manifest lists ``listed`` (``image`` unless given) as the
    factory image. A longer device name's image beside it must not be
    taken for the board's.
    """
    assets = root / "gh" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / _factory(board)).write_bytes(image)
    (assets / _factory(board, suffix="-enterprise")).write_bytes(
        b"another device's image"
    )
    digest = hashlib.sha256(image if listed is None else listed).hexdigest()
    files = {f"targets/{_factory(board)}": digest}
    write_json(
        assets / f"{board.device}-{MANIFEST_FILE}", _manifest(board, RELEASED, files)
    )


def _base(root: Path, board: Board) -> tuple[str, bytes]:
    """Return what the drill starts from.

    That is the run that built its image, and the image.

    Its manifest is that build's, its profile drill-base, its files the
    image and this build's emulator firmware, as emu-prepare checks
    them.
    """
    base = root / "work" / "out" / board.id / "drill-base"
    (image,) = (base / "targets").iterdir()
    assert image.name == _factory(board)
    manifest = read_manifest(base)
    assert manifest.profile == "drill-base"
    assert manifest.files == {
        f"targets/{image.name}": hashlib.sha256(image.read_bytes()).hexdigest(),
        "u-boot-qemu.bin": hashlib.sha256(
            b"this build's emulator firmware"
        ).hexdigest(),
    }
    return manifest.run, image.read_bytes()


@spec(
    CAPABILITY, "The drill from the latest stable release", "Drill base of each board"
)
def test_each_drill_starts_from_the_board_s_latest_release(tmp_path: Path) -> None:
    board, other = load_all()[:2]
    _release(tmp_path, board, b"the released factory image")
    result = _drill_base(tmp_path, board, TAG)
    assert result.returncode == 0, result.stderr
    assert f"drill base: {TAG}, the latest stable release" in result.stderr
    assert _base(tmp_path, board) == (RELEASED, b"the released factory image")
    # A board that no stable release carries yet starts from this
    # build...
    result = _drill_base(tmp_path, other, TAG)
    assert result.returncode == 0, result.stderr
    assert f"carries no {other.id}" in result.stderr
    assert _base(tmp_path, other) == (THIS_BUILD, b"this build's factory image")
    # ...as every board does before the first release.
    first = tmp_path / "first"
    result = _drill_base(first, board, None)
    assert result.returncode == 0, result.stderr
    assert "no stable release yet" in result.stderr
    assert _base(first, board) == (THIS_BUILD, b"this build's factory image")


@spec(
    CAPABILITY, "The drill from the latest stable release", "Drill base cannot be had"
)
@pytest.mark.parametrize("failure", ["lookup", "image"])
def test_a_drill_base_that_cannot_be_had_stops_the_drill(
    failure: str, tmp_path: Path
) -> None:
    board = load_all()[0]
    if failure == "lookup":
        result = _drill_base(tmp_path, board, None, error="gh: Server Error (HTTP 502)")
        refusal = "cannot look up the latest release"
    else:
        _release(
            tmp_path, board, b"a changed factory image", listed=b"the released one"
        )
        result = _drill_base(tmp_path, board, TAG)
        refusal = f"{board.device}-manifest.json lists"
    assert result.returncode != 0
    assert refusal in result.stderr, result.stderr
    assert not (
        tmp_path / "work" / "out" / board.id / "drill-base" / MANIFEST_FILE
    ).exists()
