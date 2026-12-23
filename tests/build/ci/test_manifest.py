"""build/ci: a build hands on its image and kmods with a manifest."""

import re
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import git, process
from orbyt_tests.model.boards import load
from orbyt_tests.model.outputs import MANIFEST_FILE, sha256
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.shell import library

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.outputs import Manifest

CAPABILITY = "build/ci"
IMAGES = ("targets/*-factory.img.gz", "targets/*-sysupgrade.tar.gz")
KMODS = "targets/packages/packages.adb"


@spec(CAPABILITY, "Image and kmods under one manifest", "Complete manifest")
def test_the_manifest_describes_the_build(
    router: Router, build_output: Path, manifest: Manifest
) -> None:
    files = manifest.files
    assert manifest.run
    assert manifest.upstream_lock_sha256 == sha256(REPO_DIR / "upstream.lock")
    # It lists every other file of the build, each by its path in it.
    held = {
        path.relative_to(build_output).as_posix()
        for path in build_output.rglob("*")
        if path.is_file() and path.name != MANIFEST_FILE
    }
    assert files.keys() == held
    # It names the board the images were built for, and its device,
    # after which OpenWrt names them.
    device = load(manifest.board).device
    assert manifest.device == device
    images = [path for pattern in IMAGES for path in build_output.glob(pattern)]
    assert len(images) == len(IMAGES)
    for image in images:
        assert f"-{device}-" in image.name
        assert files[image.relative_to(build_output).as_posix()] == sha256(image)
    assert files[KMODS] == sha256(build_output / KMODS)
    # Its vermagic is the one of the image's kernel and of every kmod.
    vermagic = f"~{manifest.vermagic}-"
    assert vermagic in router.run("apk list -I kernel")
    index = process.run("apk", "adbdump", build_output / KMODS)
    kernels = set(re.findall(r"kernel=([^\s\"']+)", index))
    assert kernels
    assert all(vermagic in kernel for kernel in kernels), kernels


# A checkout's change since its commit: the files written, whether they
# are staged, and whether the commit a build names is then -dirty.
CHANGES = frozendict(
    {
        "clean": ((), False, False),
        "an untracked file": (("new",), False, True),
        "an ignored file": (("ignored",), False, False),
        "a tracked file changed": (("tracked",), False, True),
        "a change staged": (("tracked",), True, True),
    }
)


@spec(
    CAPABILITY, "A changed working tree marked in the manifest", "A file not committed"
)
@pytest.mark.parametrize("change", CHANGES)
def test_the_commit_a_build_names(tmp_path: Path, change: str) -> None:
    written, staged, dirty = CHANGES[change]
    repository = tmp_path / "repository"
    repository.mkdir()
    git.run(repository, "init", "-q")
    (repository / ".gitignore").write_text("ignored\n", encoding="utf-8")
    (repository / "tracked").write_text("committed\n", encoding="utf-8")
    git.run(repository, "add", ".")
    git.run(
        repository,
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@localhost",
        "commit",
        "-qm",
        "1",
    )
    commit = git.run(repository, "rev-parse", "HEAD")
    for name in written:
        (repository / name).write_text("written\n", encoding="utf-8")
    if staged:
        git.run(repository, "add", *written)
    result = library("manifest", 'source_commit "$1"', str(repository))
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{commit}{'-dirty' if dirty else ''}\n"
