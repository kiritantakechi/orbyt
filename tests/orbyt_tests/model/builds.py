"""The builds of a work directory, and what the tree keeps of them.

``scripts/build.sh`` writes a build's outputs to
``out/<board>/<profile>`` in the work directory, and builds in
directories of the OpenWrt tree beside it that carry the build's name.
"""

import os
from pathlib import Path

from orbyt_tests.model.boards import Board, load_all
from orbyt_tests.model.data import read_json
from orbyt_tests.model.outputs import MANIFEST_FILE, Manifest


def openwrt_tree() -> Path:
    """Return the OpenWrt tree, for the tests marked ``build_tree``."""
    return Path(os.environ["ORBYT_WORKDIR"]) / "openwrt"


def read_manifest(build: Path) -> Manifest:
    """Return the manifest beside a build's outputs."""
    return read_json(build / MANIFEST_FILE, Manifest)


def builds_beside(build: Path) -> list[tuple[Board, Path]]:
    """Return every board's build of ``build``'s profile.

    The builds are those in the work directory of ``build``.
    """
    out, profile = build.parents[1], build.name
    return [
        (board, out / board.id / profile)
        for board in load_all()
        if (out / board.id / profile / MANIFEST_FILE).is_file()
    ]


def build_dirs(build: Path) -> list[Path]:
    """Return ``build``'s build directories in the tree: one, or none.

    None remain once the build's directories are deleted.
    """
    name = read_manifest(build).build
    return list((openwrt_tree() / "build_dir").glob(f"target-*_{name}"))
