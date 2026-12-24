"""release/publishing: the boards' signed builds assembled.

release-assemble.sh takes the session's signed build (conftest), as the
sign job hands it on (board-model D10), and lays out the release's
files: every board's, of one build and one release, with notes that name
its sources.
"""

import re
import tarfile
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.builds import read_manifest
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.keys import RELEASE
from orbyt_tests.model.outputs import (
    KMODS_INDEX,
    MANIFEST_FILE,
    Manifest,
    Stamp,
    sha256,
)
from orbyt_tests.model.publishing import NEWER, built
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.trees import linked_copy, replace
from orbyt_tests.model.workflows import Workflow

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.model.boards import Board
    from orbyt_tests.model.publishing import Publisher

CAPABILITY = "release/publishing"
LOCK = REPO_DIR / "upstream.lock"
FACTORY = "-factory.img.gz"
UPGRADE = "-sysupgrade.tar.gz"


@spec(CAPABILITY, "Publish after signing and drill", "Inspect Release contents")
def test_a_release_holds_each_board_s_signed_set(
    board: Board, signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    assert publisher.assemble(signed_boards).returncode == 0
    info = publisher.info
    assert info.boards == (board.id,)
    # Each board's set is named after its device.
    device = board.device
    assets = set(info.assets)
    named = {
        f"{device}-{name}"
        for name in ("repo.tar", "manifest.json", "manifest.json.sig")
    }
    assert {*named, "SHA256SUMS"} <= assets
    assert any(f"-{device}-" in name and name.endswith(FACTORY) for name in assets)
    assert any(f"-{device}-" in name and name.endswith(UPGRADE) for name in assets)
    sums = process.result("sha256sum", "--check", "SHA256SUMS", cwd=publisher.release)
    assert sums.returncode == 0
    # The kmods in the repository depend on the kernel the manifest
    # names.
    manifest = read_json(publisher.release / f"{device}-{MANIFEST_FILE}", Manifest)
    with tarfile.open(publisher.release / f"{device}-repo.tar") as repo:
        repo.extract(KMODS_INDEX, tmp_path / "repo", filter="data")
    index = process.run("apk", "adbdump", tmp_path / "repo" / KMODS_INDEX)
    kernels = set(re.findall(r"kernel=([^\s\"']+)", index))
    assert kernels
    assert all(manifest.vermagic in kernel for kernel in kernels), kernels


@spec(CAPABILITY, "Publish after signing and drill", "A board missing")
def test_a_release_carries_every_board(
    board: Board, signed_boards: Path, publisher: Publisher
) -> None:
    # The session has this board's build alone, and boards/ describes
    # more.
    others = sorted(other.id for other in load_all() if other.id != board.id)
    assert others
    result = publisher.assemble(signed_boards, every_board=True)
    assert result.returncode != 0
    asked = " ".join(sorted(other.id for other in load_all()))
    assert (
        f"the release is of {asked}, but {signed_boards} holds the builds of {board.id}"
        in (result.stderr)
    )
    assert not publisher.release.exists()


def _beside(board: Board, signed_repo: Path, target: Path, **fields: object) -> Path:
    """Put the build under test and another board's into ``target``.

    The other is a copy of it, whose manifest names that board and
    ``fields`` as given.
    """
    other = next(other for other in load_all() if other.id != board.id)
    target.mkdir()
    (target / board.id).symlink_to(signed_repo)
    linked_copy(signed_repo, target / other.id)
    manifest = target / other.id / MANIFEST_FILE
    content = read_json(manifest, Manifest)
    built = {"board": other.id, "device": other.device, **fields}
    write_json(manifest, content.model_copy(update=built))
    return target


@spec(
    CAPABILITY,
    "A Release as its builds were signed",
    "Boards signed as different releases",
)
def test_boards_signed_as_different_releases_are_not_mixed(
    board: Board, signed_repo: Path, tmp_path: Path, publisher: Publisher
) -> None:
    newer = Stamp(channel=RELEASE.channel, sequence=RELEASE.sequence + 1)
    signed = _beside(board, signed_repo, tmp_path / "signed", release=newer)
    result = publisher.assemble(signed)
    assert result.returncode != 0
    assert "were signed as different releases" in result.stderr
    assert not publisher.release.exists()


@spec(CAPABILITY, "A Release as its builds were signed", "Builds signed as no release")
def test_builds_signed_as_no_release_are_not_published(
    signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    signed = built(signed_boards, tmp_path / "signed", release=None)
    result = publisher.assemble(signed)
    assert result.returncode != 0
    assert "names no release" in result.stderr
    assert not publisher.release.exists()


@spec(CAPABILITY, "Artifacts come from one build", "Artifacts mixed from two builds")
def test_two_builds_are_not_mixed(
    board: Board, signed_repo: Path, tmp_path: Path, publisher: Publisher
) -> None:
    mixed = tmp_path / "mixed"
    linked_copy(signed_repo, mixed / board.id)
    (upgrade,) = (mixed / board.id / "targets").glob(f"*{UPGRADE}")
    replace(upgrade, upgrade.read_bytes() + b"another build")
    result = publisher.assemble(mixed)
    assert result.returncode != 0
    assert f"the files in {mixed / board.id} are not those" in result.stderr
    assert not publisher.release.exists()


@spec(
    CAPABILITY, "Artifacts come from one build", "Boards built from different sources"
)
@pytest.mark.parametrize(
    "field", ["upstream_lock_sha256", "patches_sha256", "openwrt_head"]
)
def test_boards_from_different_sources_are_not_mixed(
    board: Board, signed_repo: Path, tmp_path: Path, publisher: Publisher, field: str
) -> None:
    # Beside the build under test, a build of another board from other
    # sources.
    source = "0" * len(getattr(read_manifest(signed_repo), field))
    signed = _beside(board, signed_repo, tmp_path / "signed", **{field: source})
    result = publisher.assemble(signed)
    assert result.returncode != 0
    assert f"were built from different sources: their {field} differs" in result.stderr
    assert not publisher.release.exists()


@spec(
    CAPABILITY,
    "Artifacts come from one build",
    "Boards built from different commits of this repository",
)
def test_boards_from_different_commits_are_not_mixed(
    board: Board, signed_repo: Path, tmp_path: Path, publisher: Publisher
) -> None:
    signed = _beside(board, signed_repo, tmp_path / "signed", commit=NEWER)
    result = publisher.assemble(signed)
    assert result.returncode != 0
    assert "were built from different sources: their commit differs" in result.stderr
    assert not publisher.release.exists()


@spec(CAPABILITY, "One Release of a run", "The tag of the builds")
def test_a_tag_names_the_builds_alone(
    signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    signed = built(signed_boards, tmp_path / "signed", commit_date="2026-12-13")
    assert publisher.assemble(signed).returncode == 0
    openwrt = next(
        line.split()[2]
        for line in LOCK.read_text(encoding="utf-8").splitlines()
        if line.startswith("openwrt ")
    )
    assert publisher.info.tag == f"r20261213-{openwrt[:7]}-{RELEASE.sequence}"


@spec(CAPABILITY, "Traceable release notes", "View release notes")
def test_release_notes_name_the_sources(
    signed_repo: Path, signed_boards: Path, publisher: Publisher
) -> None:
    assert publisher.assemble(signed_boards).returncode == 0
    notes = publisher.info.notes
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            assert line.split()[2] in notes
    assert read_manifest(signed_repo).patches_sha256 in notes


@spec(CAPABILITY, "Traceable release notes", "A lock that is not the builds'")
def test_a_lock_that_is_not_the_builds_is_refused(
    signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    signed = built(signed_boards, tmp_path / "signed", upstream_lock_sha256="0" * 64)
    result = publisher.assemble(signed)
    assert result.returncode != 0
    assert f"{LOCK} is not the upstream.lock the builds were made from" in result.stderr
    assert not publisher.release.exists()


@spec(CAPABILITY, "Traceable release notes", "The lock of the commit built")
def test_the_notes_name_the_lock_of_the_commit_built(
    signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    # The publish job runs main's code (release/signing) and names the
    # lock of the commit the run built: a bump branch's moved one.
    publish = Workflow.load("build").jobs["publish"]
    _, built_from = publish.using("actions/checkout")
    checkout = built_from["with"]
    assert checkout["sparse-checkout"] == "upstream.lock"
    assert "ref" not in checkout
    assemble = publish.step("Assemble")["run"]
    assert f"--lock {checkout['path']}/upstream.lock" in assemble
    lines = LOCK.read_text(encoding="utf-8").splitlines()
    moved = "f" * 40
    lock = tmp_path / "upstream.lock"
    lock.write_text(
        "\n".join(
            line.replace(line.split()[2], moved) if line.startswith("luci ") else line
            for line in lines
        )
        + "\n",
        encoding="utf-8",
    )
    signed = built(
        signed_boards, tmp_path / "signed", upstream_lock_sha256=sha256(lock)
    )
    result = publisher.assemble(signed, "--lock", str(lock))
    assert result.returncode == 0, result.stderr
    assert f"- luci `{moved}`" in publisher.info.notes
