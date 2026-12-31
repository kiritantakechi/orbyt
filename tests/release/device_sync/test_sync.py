"""release/device-sync: what orbyt-sync downloads, and how.

Through the proxy, once it holds the router's traffic; a release whole
and as its signed manifest lists it, of this board, or nothing of it.
"""

import io
import shutil
import subprocess
import sys
import tarfile
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.ab import VALIDATION_LIMIT
from orbyt_tests.device.paths import scratch
from orbyt_tests.device.storage import wait_mounted
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.outputs import KMODS_INDEX, RELEASE_FILE, Manifest, Release
from orbyt_tests.model.poll import holds, until
from orbyt_tests.model.trees import linked_copy, replace
from orbyt_tests.sandbox import releases
from orbyt_tests.sandbox.internet import RELEASES
from orbyt_tests.services import sync
from orbyt_tests.services.proxy import BACKEND, as_lifeline, wait_proxy
from orbyt_tests.services.sync import LOCAL, REPOSITORY, UPGRADE

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from orbyt_tests.model.boards import Board
    from orbyt_tests.model.keys import Keys
    from orbyt_tests.sandbox.isp import ISP
    from orbyt_tests.services.sync import Releases

CAPABILITY = "release/device-sync"
# A package of the build that the image does not carry.
KMOD = "kmod-dummy"
# Where a cut download stops: well into every asset but the signature.
CUT = 1 << 20
# The byte a changed image has changed.
CHANGED = 1 << 20
# A sync run in the background: what it said, and its exit status.
SYNC_OUT = scratch("sync-out")
SYNC_STATUS = scratch("sync-status")
# The checksums a release's manifest lists, written out to be checked.
SUMS = scratch("sync-sums")
# What the sync says while it waits for the proxy to hold the router's
# traffic.
WAITING = f"orbyt-sync: waiting for {BACKEND.name} to hold the router's traffic"
# How long the waiting sync is watched for a request: a sync that did
# not wait sends its first at once.
WATCHED = 5
# How long the proxy may take to start and hold the router's traffic.
START_TIMEOUT = 120
# Release names that are no plain file name, as a misbehaving service
# could give.
NOT_FILE_NAMES = ("..", "r1/../..", "it's")
# What a package archive may carry beside the packages: a manifest, an
# upgrade image, a link out of the repository, of either kind.
NOT_PACKAGES = (
    ("manifest.json", tarfile.REGTYPE),
    ("targets/r1-sysupgrade.tar.gz", tarfile.REGTYPE),
    ("packages/out", tarfile.SYMTYPE),
    ("packages/shadow", tarfile.LNKTYPE),
)
# Where the links point.
OUTSIDE = "/etc/shadow"
# A release's own files, beside those its manifest lists.
MANIFEST = ("manifest.json", "manifest.json.sig")
# The program that reads a release's manifest for orbyt-sync.
READER = "/usr/libexec/orbyt-sync/release"


@spec(CAPABILITY, "Sync through the proxy", "Router cannot reach GitHub directly")
def test_sync_goes_through_the_proxy(repository: Releases, isp: ISP) -> None:
    router = repository.router
    tag = repository.publish()
    with isp.blocking(RELEASES[1]):
        # The router's direct path: a lifeline's, which the proxy
        # sends direct.
        direct = (
            f"{as_lifeline(router, 'ntpd')} -q -T 10 -O /dev/null"
            f" https://{RELEASES[0]}/repos/{REPOSITORY}/releases"
        )
        assert router.returncode(direct) != 0
        ok, said = repository.sync()
    assert ok, said
    assert f"{tag} is current" in said
    assert repository.current() == tag


@spec(CAPABILITY, "The sync waits for its datapath", "The sync starts before the proxy")
def test_the_sync_waits_for_the_proxy(repository: Releases, isp: ISP) -> None:
    router = repository.router
    tag = repository.publish()
    with isp.blocking(RELEASES[1]):
        # The proxy stays enabled, its datapath gone until it starts
        # again.
        router.run(f"{BACKEND.service} stop")
        try:
            router.run(f"rm -f {SYNC_OUT} {SYNC_STATUS}")
            router.detach(f"orbyt-sync >{SYNC_OUT} 2>&1; echo $? >{SYNC_STATUS}")
            until(
                lambda: WAITING in (router.try_run(f"cat {SYNC_OUT}") or ""),
                timeout=START_TIMEOUT,
                what="the sync waiting for the proxy",
            )
            # The sync waits for the datapath that is not there yet, and
            # asks nothing meanwhile.
            holds(
                lambda: (
                    router.returncode(f"test -e {SYNC_STATUS}") != 0
                    and repository.downloads(tag) == []
                ),
                what="the sync waiting and asking nothing",
                during=WATCHED,
            )
        finally:
            router.run(f"{BACKEND.service} start")
            wait_proxy(router)
        status = until(
            lambda: router.try_run(f"cat {SYNC_STATUS}"),
            timeout=sync.TIMEOUT,
            what="the sync's end",
        )
    assert status.strip() == "0", router.run(f"cat {SYNC_OUT}; {sync.LOG}")
    assert repository.current() == tag


PLAINTEXT_WATCH = """
import pathlib, socket, sys
with socket.create_server((sys.argv[1], 0)) as server:
    print(server.getsockname()[1], flush=True)
    connection, _ = server.accept()
    connection.close()
    pathlib.Path(sys.argv[2]).write_text("connected\\n", encoding="utf-8")
"""


def _refuse_plaintext_redirect(
    repository: Releases, tag: str, previous: str, touched: Path
) -> None:
    """Verify an HTTPS-to-HTTP asset redirect is refused unfollowed."""
    inet = repository.online.network["inet"]
    with subprocess.Popen(
        inet.argv(sys.executable, "-c", PLAINTEXT_WATCH, RELEASES[1], str(touched)),
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ) as watch:
        try:
            assert watch.stdout is not None
            port = int(watch.stdout.readline().strip())
            plain = f"http://{RELEASES[0]}:{port}/objects/{REPOSITORY}/{tag}/asset"
            releases.redirect(repository.root, REPOSITORY, tag, plain)
            try:
                ok, said = repository.sync()
            finally:
                releases.redirect(repository.root, REPOSITORY, tag, None)
        finally:
            watch.kill()
            watch.wait()
    assert not ok
    assert "the current release stays" in said
    assert not touched.exists()
    assert repository.downloads(tag) == []
    assert repository.current() == previous
    assert tag not in repository.kept()


@spec(
    CAPABILITY,
    "A release current only when complete and verified",
    "Sync interrupted midway",
)
def test_an_interrupted_sync_changes_nothing(
    repository: Releases, tmp_path: Path
) -> None:
    router = repository.router
    previous = repository.synced()
    tag = repository.publish()
    _refuse_plaintext_redirect(repository, tag, previous, tmp_path / "plaintext")
    releases.cut(repository.root, REPOSITORY, tag, CUT)
    try:
        ok, said = repository.sync()
    finally:
        releases.cut(repository.root, REPOSITORY, tag, None)
    assert not ok
    assert "the current release stays" in said
    assert repository.current() == previous
    assert tag not in repository.kept()
    # What apk and orbyt-update read is the previous release's.
    for path in (KMODS_INDEX, UPGRADE):
        assert f"/releases/{previous}/" in router.run(
            f"readlink -f {LOCAL}/current/{path}"
        )
    assert KMOD in router.run(f"apk search {KMOD}")
    # The next sync that gets through makes it current.
    ok, said = repository.sync()
    assert ok, said
    assert repository.current() == tag


@spec(
    CAPABILITY,
    "A release current only when complete and verified",
    "File that does not match the manifest",
)
def test_a_file_that_does_not_match_is_refused(
    repository: Releases, tmp_path: Path
) -> None:
    # The release is complete and its manifest is signed, but its
    # upgrade image is not the one the manifest lists.
    release = linked_copy(repository.assembled, tmp_path / "release")
    (image,) = release.glob("*-sysupgrade.tar.gz")
    changed = bytearray(image.read_bytes())
    changed[CHANGED] ^= 1
    replace(image, bytes(changed))
    tag, said = repository.refuse(release)
    assert f"{tag}: targets/{image.name} does not match the manifest" in said, said


def _with_members(archive: Path, members: Iterable[tuple[str, bytes]]) -> None:
    """Add ``members``, each a name and its tar type, to ``archive``."""
    content = b"not a package\n"
    whole = io.BytesIO()
    with (
        tarfile.open(archive) as source,
        tarfile.open(fileobj=whole, mode="w") as target,
    ):
        for member in source.getmembers():
            target.addfile(
                member, source.extractfile(member) if member.isfile() else None
            )
        for name, kind in members:
            added = tarfile.TarInfo(name)
            added.type = kind
            if kind == tarfile.REGTYPE:
                added.size = len(content)
            else:
                added.linkname = OUTSIDE
            target.addfile(added, io.BytesIO(content))
    replace(archive, whole.getvalue())


@spec(
    CAPABILITY,
    "Nothing downloaded beside the manifest's files",
    "Package archive that carries more than packages",
)
def test_a_package_archive_brings_the_listed_files_alone(
    repository: Releases, tmp_path: Path
) -> None:
    router = repository.router
    release = linked_copy(repository.assembled, tmp_path / "release")
    (archive,) = release.glob("*-repo.tar")
    _with_members(archive, NOT_PACKAGES)
    repository.take(release)
    # What is no directory in the release: what its signed manifest
    # lists, and the manifest.
    held = router.run(f"cd {LOCAL}/current/ && find . ! -type d | sed 's|^./||'")
    listed = router.run(f"{READER} checksums {LOCAL}/current/manifest.json")
    names = {line.split(maxsplit=1)[1] for line in listed.splitlines()}
    assert set(held.splitlines()) == names.union(MANIFEST)
    router.run(f"usign -V -q -m {LOCAL}/current/manifest.json -P /etc/usign/keys")


@spec(
    CAPABILITY,
    "Nothing downloaded beside the manifest's files",
    "Release name that is no file name",
)
@pytest.mark.parametrize("name", NOT_FILE_NAMES, ids=("parent", "path", "quote"))
def test_a_release_name_that_is_no_file_name_is_refused(
    repository: Releases, name: str
) -> None:
    router = repository.router
    previous = repository.synced()
    kept = repository.kept()
    tag = repository.publish()
    releases.rename(repository.root, REPOSITORY, tag, name)
    try:
        ok, said = repository.sync()
    finally:
        shutil.rmtree(repository.root / REPOSITORY / tag)
    assert not ok
    assert "is no plain file name" in said, said
    assert repository.current() == previous
    assert repository.kept() == kept
    assert router.run(f"ls -A {LOCAL}").split() == ["current", "releases"]
    assert repository.downloads(tag) == []


@spec(CAPABILITY, "Sync the device's own board", "Release with several boards")
def test_a_release_of_several_boards(
    repository: Releases, board: Board, tmp_path: Path
) -> None:
    # The release carries this board's set and, under another board's
    # device name, a set that is no build at all: the router must not
    # even fetch it.
    other = next(other for other in load_all() if other.id != board.id)
    release = linked_copy(repository.assembled, tmp_path / "release")
    for asset in [path for path in release.iterdir() if board.device in path.name]:
        foreign = release / asset.name.replace(board.device, other.device)
        foreign.write_bytes(b"another board's asset\n")
    info = read_json(release / RELEASE_FILE, Release)
    assets = tuple(
        sorted(path.name for path in release.iterdir() if path.name != RELEASE_FILE)
    )
    write_json(release / RELEASE_FILE, info.model_copy(update={"assets": assets}))
    tag = repository.take(release)
    fetched = repository.downloads(tag)
    assert fetched
    assert all(board.device in name for name in fetched), fetched
    # The upgrade command takes the board's own image, which passes its
    # checks.
    router = repository.router
    (image,) = router.run(f"ls {LOCAL}/current/{UPGRADE}").split()
    assert f"-{board.device}-" in image
    router.run("orbyt-update -T", timeout=VALIDATION_LIMIT)


@spec(CAPABILITY, "Sync the device's own board", "Another board's manifest")
def test_another_board_s_build_is_refused(
    repository: Releases,
    board: Board,
    signer: Keys,
    tmp_path: Path,
) -> None:
    # Under the device's name, a validly signed manifest of another
    # board's build.
    other = next(other for other in load_all() if other.id != board.id)
    release = linked_copy(repository.assembled, tmp_path / "release")
    manifest = release / f"{board.device}-manifest.json"
    content = read_json(manifest, Manifest)
    write_json(
        manifest, content.model_copy(update={"board": other.id, "device": other.device})
    )
    signer.sign_file(manifest)
    _, said = repository.refuse(release)
    assert f"of a build for {other.device}, not for {board.device}" in said, said


@spec(
    CAPABILITY,
    "A release current only when complete and verified",
    "Power cut right after a sync",
)
def test_a_release_survives_a_power_cut(repository: Releases) -> None:
    router = repository.router
    # What the module set up reaches the flash here; the release is
    # orbyt-sync's to write out.
    router.run("sync")
    tag = repository.take()
    router.disconnect()
    router.emulator.power_cut()
    router.emulator.power_on()
    router.wait_ready()
    repository.online.reconnected()
    wait_mounted(router)
    repository.settled()
    assert repository.current() == tag
    # The sums in a file first: a helper that failed must not leave
    # sha256sum nothing to check, and so nothing to fail.
    checked = router.run(
        f"{READER} checksums {LOCAL}/current/manifest.json"
        f" >{SUMS} && cd {LOCAL}/current"
        f" && sha256sum -c {SUMS} 2>&1; echo exit=$?",
        timeout=120,
    )
    assert checked.endswith("exit=0"), checked
