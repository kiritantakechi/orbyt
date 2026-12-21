"""release/device-sync: the router's local repository of releases.

orbyt-sync keeps the repository.

The module's router is online, resolves and trusts the emulated
internet, and runs honk with the test configuration, which routes the
Releases stand-in through the proxy as an administrator routes GitHub.
The releases are the session's signed build, assembled once
(release-assemble.sh) and published under a new tag for each release in
the stand-in's repository orbyt/sync, where orbyt-sync is pointed. The
test without a data disk comes first: the data disk comes with the first
test that asks for it and stays for the module.
"""

import io
import itertools
import shutil
import subprocess
import tarfile
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.ab import boot_area_sha256, other, slot, slot_sha256
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.paths import CRONTAB, scratch
from orbyt_tests.device.storage import MOUNT, wait_mounted
from orbyt_tests.device.trust import trust_ca, trust_keys
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.data import JSONObject, read_json, write_json
from orbyt_tests.model.keys import RELEASE
from orbyt_tests.model.outputs import RELEASE_FILE, Manifest, Release, Stamp
from orbyt_tests.model.poll import holds, until
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.trees import linked_copy, replace
from orbyt_tests.sandbox import releases
from orbyt_tests.sandbox.internet import RELEASES
from orbyt_tests.sandbox.net import DIRECT_TARGET, PROXIED_TARGET, PROXY
from orbyt_tests.services.datapath import as_lifeline, proxy_on, wait_proxy_gone

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk
    from orbyt_tests.model.boards import Board
    from orbyt_tests.model.keys import Keys
    from orbyt_tests.sandbox.isp import ISP
    from orbyt_tests.services.datapath import Online

CAPABILITY = "release/device-sync"
ASSEMBLE = REPO_DIR / "scripts" / "release-assemble.sh"
REPOSITORY = "orbyt/sync"
LOCAL = f"{MOUNT}/repo"
UPGRADE = "targets/*-sysupgrade.tar.gz"
# A kmod of the build that the image does not carry, and its module.
KMOD = ("kmod-dummy", "dummy")
KEEP = 3
# Where a cut download stops: well into every asset but the signature.
CUT = 1 << 20
# The byte a tampered image has changed.
TAMPERED = 1 << 20
SYNC_TIMEOUT = 900
# A sync run in the background: what it said, and its exit status.
SYNC_OUT = scratch("sync-out")
SYNC_STATUS = scratch("sync-status")
# The checksums a release's manifest lists, written out to be checked.
SUMS = scratch("sync-sums")
# What the sync says while it waits for honk to hold the router's
# traffic.
WAITING = "orbyt-sync: waiting for honk to hold the router's traffic"
# How long the waiting sync is watched for a request: a sync that did
# not wait sends its first at once.
WATCHED = 5
# How long honk may take to start and hold the WAN.
START_TIMEOUT = 120
# What the router logged around a failed sync: its fetch goes through
# honk, which can refuse it.
SYNC_LOG = "logread | grep -E 'orbyt-sync|honk' | tail -n 40"
# Release names that are no plain file name, as a misbehaving service
# could give.
NOT_FILE_NAMES = ("..", "r1/../..", "it's")
# What a package archive must not carry beside the packages: a manifest,
# an upgrade image, a link out of the repository, of either kind.
NOT_PACKAGES = (
    ("manifest.json", tarfile.REGTYPE),
    ("targets/r1-sysupgrade.tar.gz", tarfile.REGTYPE),
    ("packages/out", tarfile.SYMTYPE),
    ("packages/shadow", tarfile.LNKTYPE),
)
# Where the links point.
OUTSIDE = "/etc/shadow"
# The first boot script that writes the daily sync's line, as a new
# slot runs it, and the line at a time of the administrator's.
SYNC_DEFAULTS = "/rom/etc/uci-defaults/82-orbyt-sync"
MOVED = "7 3 * * * /usr/sbin/orbyt-sync 2>&1 | logger -t orbyt-sync"
# The page's check answers once sysupgrade has checked the whole image,
# its signature and its contents. Under emulation that took longer than
# a web call's usual 30 s in run 47847020464, on a runner of the usual
# speed.
CHECK_TIMEOUT = 120
# How long an upgrade from the page may take to write the slot and boot
# it, and the trial boot to be confirmed.
UPGRADE_TIMEOUT = 900
CONFIRM_TIMEOUT = 400


@dataclass(slots=True)
class Releases:
    """The stand-in's repository orbyt/sync and the router.

    The router syncs from the repository.
    """

    online: Online
    assembled: Path
    root: Path
    runs: Iterator[int] = field(default_factory=lambda: itertools.count(1))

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

    def sync(self, *options: str) -> tuple[bool, str]:
        """Run orbyt-sync; return whether it succeeded and what it said.

        A failed sync's text ends with what the router logged around it.
        """
        output = self.router.run(
            f"orbyt-sync {' '.join(options)} 2>&1; echo $?", timeout=SYNC_TIMEOUT
        ).splitlines()
        ok, said = output[-1] == "0", "\n".join(output[:-1])
        if not ok:
            said += f"\n--- the router's log ---\n{self.router.run(SYNC_LOG)}"
        return ok, said

    def current(self) -> str | None:
        """Return the tag of the current release, or None."""
        target = self.router.run(f"readlink {LOCAL}/current || true")
        return target.removeprefix("releases/") or None

    def kept(self) -> list[str]:
        """Return the tags of the releases on the data disk.

        The latest current one comes first.
        """
        return self.router.run(f"ls -1t {LOCAL}/releases").split()

    def synced(self) -> str:
        """Return the current release, syncing one if there is none."""
        if (current := self.current()) is not None:
            return current
        tag = self.publish()
        ok, said = self.sync()
        assert ok, said
        return tag


@pytest.fixture(scope="module")
def stand_in(
    proxy: Online,
    trusted_ca: Online,
    board: Board,
    signed_boards: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Releases]:
    """Assemble the signed build as a release.

    Point the router's orbyt-sync at the stand-in.
    """
    del trusted_ca  # requested for the router's trust in the stand-in
    assembled = tmp_path_factory.mktemp("sync") / "release"
    subprocess.run(
        [ASSEMBLE, signed_boards, assembled, "--boards", board.id],
        check=True,
        capture_output=True,
    )
    proxy.router.run(
        f"uci set orbyt-sync.main.api=https://{RELEASES[0]}"
        f" && uci set orbyt-sync.main.repository={REPOSITORY} && uci commit orbyt-sync"
    )
    root = proxy.network.layout.releases
    yield Releases(proxy, assembled, root)
    shutil.rmtree(root / REPOSITORY, ignore_errors=True)


@pytest.fixture(scope="module")
def data_disk(stand_in: Releases, data_disk: Disk) -> Disk:
    """Plug in the data disk; return it once its mount's work is done.

    The mount restarts honk onto the disk and starts a sync of its own,
    through procd's triggers, which may run after the mount shows: a
    test's sync during the restart loses honk's datapath halfway (run
    48290797563), and one after the mount's own waits for its lock.
    """
    router = stand_in.router
    proxy_on(router, "data disk")
    until(
        lambda: not router.trigger_commands() and not router.pids("orbyt-sync"),
        timeout=SYNC_TIMEOUT,
        what="the mount's sync done",
    )
    return data_disk


@spec(
    CAPABILITY, "Missing data disk does not affect operation", "No data disk attached"
)
def test_without_the_data_disk(stand_in: Releases) -> None:
    router = stand_in.router
    assert router.returncode(f"grep -q ' {MOUNT} ' /proc/mounts") != 0, (
        "a data disk is there"
    )
    installed = router.run(f"apk add {KMOD[0]} 2>&1 || true")
    assert f"{LOCAL}/current/" in installed, installed
    assert router.returncode(f"apk info -e {KMOD[0]}") != 0
    ok, said = stand_in.sync()
    assert not ok
    assert "there is no local repository" in said
    # The router routes as ever, the proxy included.
    online = stand_in.online
    client = online.client()
    assert client.probe("tcp", DIRECT_TARGET[0])["address"] == online.wan_address
    assert client.probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


@spec(CAPABILITY, "Sync through the proxy", "Router cannot reach GitHub directly")
def test_sync_goes_through_the_proxy(
    stand_in: Releases, data_disk: Disk, isp: ISP
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    tag = stand_in.publish()
    with isp.blocking(RELEASES[1]):
        # The router's direct path: a lifeline's, which honk's rules
        # send direct.
        direct = (
            f"{as_lifeline(router, 'ntpd')} -q -T 10 -O /dev/null"
            f" https://{RELEASES[0]}/repos/{REPOSITORY}/releases"
        )
        assert router.returncode(direct) != 0
        ok, said = stand_in.sync()
    assert ok, said
    assert f"{tag} is current" in said
    assert stand_in.current() == tag


@spec(CAPABILITY, "The sync waits for its datapath", "The sync starts before the proxy")
def test_the_sync_waits_for_the_proxy(
    stand_in: Releases, data_disk: Disk, isp: ISP
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    tag = stand_in.publish()
    with isp.blocking(RELEASES[1]):
        # honk stays enabled, its datapath gone until it starts again.
        # The sync starts once the stopped honk's programs are off the
        # WAN (run 48928587077 started it while they were still there).
        router.run("/etc/init.d/honk stop")
        try:
            wait_proxy_gone(router)
            router.run(f"rm -f {SYNC_OUT} {SYNC_STATUS}")
            router.detach(f"orbyt-sync >{SYNC_OUT} 2>&1; echo $? >{SYNC_STATUS}")
            until(
                lambda: WAITING in (router.try_run(f"cat {SYNC_OUT}") or ""),
                timeout=START_TIMEOUT,
                what="the sync waiting for honk",
            )
            # The sync waits for the WAN honk does not hold yet, and
            # asks nothing meanwhile.
            holds(
                lambda: (
                    router.returncode(f"test -e {SYNC_STATUS}") != 0
                    and releases.downloads(stand_in.root, REPOSITORY, tag) == []
                ),
                what="the sync waiting and asking nothing",
                during=WATCHED,
            )
        finally:
            router.run("/etc/init.d/honk start")
        status = until(
            lambda: router.try_run(f"cat {SYNC_STATUS}"),
            timeout=SYNC_TIMEOUT,
            what="the sync's end",
        )
    assert status.strip() == "0", router.run(f"cat {SYNC_OUT}; {SYNC_LOG}")
    assert stand_in.current() == tag


@spec(
    CAPABILITY,
    "A release current only when complete and verified",
    "Sync interrupted midway",
)
def test_an_interrupted_sync_changes_nothing(
    stand_in: Releases, data_disk: Disk
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    previous = stand_in.synced()
    tag = stand_in.publish()
    releases.cut(stand_in.root, REPOSITORY, tag, CUT)
    try:
        ok, said = stand_in.sync()
    finally:
        releases.cut(stand_in.root, REPOSITORY, tag, None)
    assert not ok
    assert "the current release stays" in said
    assert stand_in.current() == previous
    assert tag not in stand_in.kept()
    # What apk and orbyt-update read is the previous release's.
    for path in ("targets/packages/packages.adb", UPGRADE):
        assert f"/releases/{previous}/" in router.run(
            f"readlink -f {LOCAL}/current/{path}"
        )
    assert KMOD[0] in router.run(f"apk search {KMOD[0]}")
    # The next sync that gets through makes it current.
    ok, said = stand_in.sync()
    assert ok, said
    assert stand_in.current() == tag


@spec(
    CAPABILITY,
    "A release current only when complete and verified",
    "File that does not match the manifest",
)
def test_a_file_that_does_not_match_is_refused(
    stand_in: Releases, data_disk: Disk, tmp_path: Path
) -> None:
    del data_disk  # the local repository's place
    previous = stand_in.synced()
    # The release is complete and its manifest is signed, but its
    # upgrade image is not the one the manifest lists.
    release = linked_copy(stand_in.assembled, tmp_path / "release")
    (image,) = release.glob("*-sysupgrade.tar.gz")
    changed = bytearray(image.read_bytes())
    changed[TAMPERED] ^= 1
    replace(image, bytes(changed))
    tag = stand_in.publish(release)
    ok, said = stand_in.sync()
    assert not ok
    assert f"{tag}: targets/{image.name} does not match the manifest" in said, said
    assert stand_in.current() == previous
    assert tag not in stand_in.kept()


def _with_member(archive: Path, name: str, kind: bytes) -> None:
    """Add a member ``name`` of tar type ``kind`` to ``archive``."""
    added = tarfile.TarInfo(name)
    added.type = kind
    content = b"not a package\n" if kind == tarfile.REGTYPE else b""
    added.size = len(content)
    if kind in {tarfile.SYMTYPE, tarfile.LNKTYPE}:
        added.linkname = OUTSIDE
    whole = io.BytesIO()
    with (
        tarfile.open(archive) as source,
        tarfile.open(fileobj=whole, mode="w") as target,
    ):
        for member in source.getmembers():
            target.addfile(
                member, source.extractfile(member) if member.isfile() else None
            )
        target.addfile(added, io.BytesIO(content))
    replace(archive, whole.getvalue())


@spec(
    CAPABILITY,
    "Nothing downloaded beside the manifest's files",
    "Package archive that carries more than packages",
)
@pytest.mark.parametrize(
    ("name", "kind"), NOT_PACKAGES, ids=("manifest", "image", "symlink", "hard-link")
)
def test_a_package_archive_with_more_is_refused(
    stand_in: Releases, data_disk: Disk, tmp_path: Path, name: str, kind: bytes
) -> None:
    del data_disk  # the local repository's place
    previous = stand_in.synced()
    release = linked_copy(stand_in.assembled, tmp_path / "release")
    (archive,) = release.glob("*-repo.tar")
    _with_member(archive, name, kind)
    tag = stand_in.publish(release)
    ok, said = stand_in.sync()
    assert not ok
    assert f"{tag}: the package repository holds {name}, which is no package" in said, (
        said
    )
    assert stand_in.current() == previous
    assert tag not in stand_in.kept()


@spec(
    CAPABILITY,
    "Nothing downloaded beside the manifest's files",
    "Release name that is no file name",
)
@pytest.mark.parametrize("name", NOT_FILE_NAMES, ids=("parent", "path", "quote"))
def test_a_release_name_that_is_no_file_name_is_refused(
    stand_in: Releases, data_disk: Disk, name: str
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    previous = stand_in.synced()
    kept = stand_in.kept()
    tag = stand_in.publish()
    releases.rename(stand_in.root, REPOSITORY, tag, name)
    try:
        ok, said = stand_in.sync()
    finally:
        shutil.rmtree(stand_in.root / REPOSITORY / tag)
    assert not ok
    assert "is no plain file name" in said, said
    assert stand_in.current() == previous
    assert stand_in.kept() == kept
    assert router.run(f"ls -A {LOCAL}/.incoming") == ""
    assert releases.downloads(stand_in.root, REPOSITORY, tag) == []


@spec(CAPABILITY, "apk uses the local repository", "Install a kmod with WAN down")
def test_a_kmod_installs_with_the_wan_down(stand_in: Releases, data_disk: Disk) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    stand_in.synced()
    assert router.returncode(f"apk info -e {KMOD[0]}") != 0, "the image carries it"
    router.run("ifdown wan")
    try:
        router.run(f"apk add {KMOD[0]}", timeout=120)
        router.run(f"modprobe {KMOD[1]}")
        assert KMOD[1] in router.run("cut -d' ' -f1 /proc/modules").split()
    finally:
        router.run(f"rmmod {KMOD[1]}; apk del {KMOD[0]}; ifup wan")
        stand_in.online.reconnected()


def _flip_a_bit(router: Router, path: str, at: int) -> None:
    """Change one byte of a file on the router: one bit of it."""
    router.run(
        'ucode -e \'let f = require("fs").open(ARGV[0], "r+"), at = +ARGV[1];'
        " f.seek(at); let b = ord(f.read(1)); f.seek(at);"
        " f.write(chr(b ^ 1)); f.close();'"
        f" -- {path} {at}"
    )


@spec(CAPABILITY, "Upgrade from local files", "Tampered image")
def test_a_tampered_image_is_refused(
    stand_in: Releases, data_disk: Disk, build_output: Path
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    stand_in.synced()
    image = router.run(f"ls {LOCAL}/current/{UPGRADE}")
    slots = {which: slot_sha256(router, which) for which in ("a", "b")}
    written = (slot(router), slots, boot_area_sha256(router))
    router.run(f"cp {image} {image}.whole")
    (unsigned,) = build_output.glob(UPGRADE)
    try:
        _flip_a_bit(router, image, TAMPERED)
        tampered = router.run("orbyt-update 2>&1 || true", timeout=300)
        assert "Image check failed" in tampered, tampered
        # An image without a signature is refused as well: this build's
        # own.
        router.put(unsigned, image)
        refused = router.run("orbyt-update 2>&1 || true", timeout=300)
        assert "Image check failed" in refused, refused
    finally:
        router.run(f"mv {image}.whole {image}")
    slots = {which: slot_sha256(router, which) for which in ("a", "b")}
    assert (slot(router), slots, boot_area_sha256(router)) == written


@spec(CAPABILITY, "Upgrade from local files", "Another image beside the release's")
def test_the_upgrade_takes_the_manifest_s_image(
    stand_in: Releases, data_disk: Disk
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    stand_in.synced()
    (image,) = router.run(f"ls {LOCAL}/current/{UPGRADE}").split()
    # A validly signed image, as another release's would be, under a
    # name that sorts after the release's own.
    beside = f"{LOCAL}/current/targets/zz-sysupgrade.tar.gz"
    router.run(f"cp {image} {beside}")
    try:
        said = router.run("orbyt-update -T 2>&1", timeout=300)
    finally:
        router.run(f"rm -f {beside}")
    assert f"orbyt-update: {image}" in said.splitlines(), said


@spec(CAPABILITY, "Candidates require opt-in", "Default channel")
def test_only_stable_releases_by_default(stand_in: Releases, data_disk: Disk) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    stable = stand_in.publish()
    candidate = stand_in.publish(prerelease=True)
    ok, said = stand_in.sync()
    assert ok, said
    assert stand_in.current() == stable
    assert candidate not in stand_in.kept()
    # Candidates come once the administrator asks for them.
    router.run("uci set orbyt-sync.main.channel=candidate && uci commit orbyt-sync")
    try:
        ok, said = stand_in.sync()
    finally:
        router.run("uci set orbyt-sync.main.channel=stable && uci commit orbyt-sync")
    assert ok, said
    assert stand_in.current() == candidate


def _signed_as(
    stand_in: Releases, keys: Keys, target: Path, release: Stamp | None
) -> Path:
    """Return a copy of the build's release, signed anew as ``release``.

    With None, its manifest names no release.
    """
    copy = linked_copy(stand_in.assembled, target)
    (manifest,) = copy.glob("*-manifest.json")
    content = read_json(manifest, Manifest)
    write_json(manifest, content.model_copy(update={"release": release}))
    keys.sign_file(manifest)
    return copy


@spec(
    CAPABILITY, "Candidates require opt-in", "Candidate published as a stable release"
)
def test_a_candidate_is_never_a_stable_release(
    stand_in: Releases, data_disk: Disk, release_keys: Keys | None, tmp_path: Path
) -> None:
    del data_disk  # the local repository's place
    if release_keys is None:
        pytest.skip("signing a candidate needs the session's release keys")
    router = stand_in.router
    previous = stand_in.synced()
    # A candidate that the release service calls the latest stable
    # release: as a token that may edit releases can.
    candidate = Stamp(channel="candidate", sequence=RELEASE.sequence)
    tag = stand_in.publish(
        _signed_as(stand_in, release_keys, tmp_path / "release", candidate)
    )
    ok, said = stand_in.sync()
    assert not ok
    assert "candidate release, which the stable channel does not take" in said, said
    assert f"{tag} is not taken on the stable channel" in said
    assert stand_in.current() == previous
    assert tag not in stand_in.kept()
    # A router that asks for candidates takes it.
    router.run("uci set orbyt-sync.main.channel=candidate && uci commit orbyt-sync")
    try:
        ok, said = stand_in.sync()
    finally:
        router.run("uci set orbyt-sync.main.channel=stable && uci commit orbyt-sync")
    assert ok, said
    assert stand_in.current() == tag


def _refused(
    stand_in: Releases, keys: Keys, target: Path, release: Stamp | None
) -> str:
    """Publish the build signed anew as ``release``; sync it.

    The sync must refuse it and change nothing. Return what it said.
    """
    previous = stand_in.synced()
    tag = stand_in.publish(_signed_as(stand_in, keys, target, release))
    ok, said = stand_in.sync()
    assert not ok
    assert "the current release stays" in said, said
    assert stand_in.current() == previous
    assert tag not in stand_in.kept()
    return said


@spec(CAPABILITY, "No release older than the current one", "Older release published")
def test_an_older_release_is_refused(
    stand_in: Releases, data_disk: Disk, release_keys: Keys | None, tmp_path: Path
) -> None:
    del data_disk  # the local repository's place
    if release_keys is None:
        pytest.skip("signing an older release needs the session's release keys")
    # The current release is the build's own, or a candidate of its
    # sequence.
    older = Stamp(channel="stable", sequence=RELEASE.sequence - 1)
    said = _refused(stand_in, release_keys, tmp_path / "release", older)
    assert (
        f"of release {older.sequence}, older than the current release"
        f" {RELEASE.sequence}" in said
    ), said


@spec(
    CAPABILITY,
    "No release older than the current one",
    "Manifest that names no release",
)
def test_a_release_of_no_sequence_is_refused(
    stand_in: Releases, data_disk: Disk, release_keys: Keys | None, tmp_path: Path
) -> None:
    del data_disk  # the local repository's place
    if release_keys is None:
        pytest.skip("signing a manifest anew needs the session's release keys")
    said = _refused(stand_in, release_keys, tmp_path / "release", None)
    assert "names no release: a channel and a sequence" in said, said


@spec(
    CAPABILITY,
    "No release older than the current one",
    "Older release kept on the disk",
)
def test_an_older_kept_release_is_refused(
    stand_in: Releases, data_disk: Disk, tmp_path: Path
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    previous = stand_in.synced()
    # A release on the disk that is older than the current one, as an
    # earlier sync kept it: the service offers it as the newest again.
    tag = stand_in.publish()
    older = f"{LOCAL}/releases/{tag}"
    (manifest,) = stand_in.assembled.glob("*-manifest.json")
    release = Stamp(channel="stable", sequence=RELEASE.sequence - 1)
    content = read_json(manifest, Manifest).model_copy(update={"release": release})
    write_json(tmp_path / "manifest.json", content)
    router.run(f"cp -a {LOCAL}/releases/{previous} {older}")
    try:
        router.put(tmp_path / "manifest.json", f"{older}/manifest.json")
        ok, said = stand_in.sync()
    finally:
        router.run(f"rm -rf {older}")
    assert not ok
    assert "older than the current release" in said, said
    assert stand_in.current() == previous
    assert releases.downloads(stand_in.root, REPOSITORY, tag) == []


@spec(CAPABILITY, "Keep the most recent releases", "Sync a fourth release")
def test_the_three_latest_releases_stay(stand_in: Releases, data_disk: Disk) -> None:
    del data_disk  # the local repository's place
    while len(stand_in.kept()) < KEEP:
        stand_in.publish()
        ok, said = stand_in.sync()
        assert ok, said
    kept = stand_in.kept()
    assert len(kept) == KEEP
    tag = stand_in.publish()
    ok, said = stand_in.sync()
    assert ok, said
    assert stand_in.kept() == [tag, *kept[:-1]]


@spec(CAPABILITY, "Sync the device's own board", "Release with several boards")
def test_a_release_of_several_boards(
    stand_in: Releases, data_disk: Disk, board: Board, tmp_path: Path
) -> None:
    del data_disk  # the local repository's place
    # The release carries this board's set and, under another board's
    # device name, a set that is no build at all: the router must not
    # even fetch it.
    other = next(other for other in load_all() if other.id != board.id)
    release = linked_copy(stand_in.assembled, tmp_path / "release")
    for asset in [path for path in release.iterdir() if board.device in path.name]:
        foreign = release / asset.name.replace(board.device, other.device)
        foreign.write_bytes(b"another board's asset\n")
    info = read_json(release / RELEASE_FILE, Release)
    assets = tuple(
        sorted(path.name for path in release.iterdir() if path.name != RELEASE_FILE)
    )
    write_json(release / RELEASE_FILE, info.model_copy(update={"assets": assets}))
    tag = stand_in.publish(release)
    ok, said = stand_in.sync()
    assert ok, said
    assert stand_in.current() == tag
    fetched = releases.downloads(stand_in.root, REPOSITORY, tag)
    assert fetched
    assert all(board.device in name for name in fetched), fetched
    # The upgrade command takes the board's own image, which passes its
    # checks.
    router = stand_in.router
    (image,) = router.run(f"ls {LOCAL}/current/{UPGRADE}").split()
    assert f"-{board.device}-" in image
    router.run("orbyt-update -T", timeout=300)


@spec(CAPABILITY, "Sync the device's own board", "Another board's manifest")
def test_another_board_s_build_is_refused(
    stand_in: Releases,
    data_disk: Disk,
    board: Board,
    release_keys: Keys | None,
    tmp_path: Path,
) -> None:
    del data_disk  # the local repository's place
    if release_keys is None:
        pytest.skip(
            "naming another board in a signed manifest needs the session's release keys"
        )
    previous = stand_in.synced()
    # Under the device's name, a validly signed manifest of another
    # board's build.
    other = next(other for other in load_all() if other.id != board.id)
    release = linked_copy(stand_in.assembled, tmp_path / "release")
    manifest = release / f"{board.device}-manifest.json"
    content = read_json(manifest, Manifest)
    write_json(
        manifest, content.model_copy(update={"board": other.id, "device": other.device})
    )
    release_keys.sign_file(manifest)
    tag = stand_in.publish(release)
    ok, said = stand_in.sync()
    assert not ok
    assert f"of a build for {other.device}, not for {board.device}" in said, said
    assert stand_in.current() == previous
    assert tag not in stand_in.kept()


def _settled(router: Router) -> JSONObject | None:
    """Return the releases' page once no sync runs.

    None while one does.
    """
    shown = page_answer(router, LUCI_ORBYT, "releases")
    return None if shown["syncing"] else shown


@spec(CAPABILITY, "The local repository in the web interface", "The releases' page")
def test_the_releases_page_shows_the_local_repository(
    stand_in: Releases, data_disk: Disk, board: Board
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    current = stand_in.synced()
    shown = page_answer(router, LUCI_ORBYT, "releases")
    assert (shown["mounted"], shown["current"]) == (True, current)
    assert sorted(release["tag"] for release in shown["releases"]) == sorted(
        stand_in.kept()
    )
    assert shown["device"] == board.device
    assert shown["channel"] == "stable"
    assert shown["system"]["name"]


@spec(CAPABILITY, "The local repository in the web interface", "Sync from the page")
def test_a_sync_from_the_page(stand_in: Releases, data_disk: Disk) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    stand_in.synced()
    tag = stand_in.publish()
    assert page_answer(router, LUCI_ORBYT, "release_sync") == {"ok": True}
    until(
        lambda: stand_in.current() == tag,
        timeout=SYNC_TIMEOUT,
        what=f"{tag} current",
    )
    shown = until(lambda: _settled(router), timeout=60, what="the sync ended")
    assert shown["current"] == tag
    # A sync since the boot, which the page knows by the sync's lock:
    # the log's lines of it roll away.
    assert shown["synced"]
    assert any(f"{tag} is current" in line for line in shown["log"]), shown["log"]


@spec(CAPABILITY, "A sync every day", "The sync's time across an upgrade")
def test_the_daily_sync_keeps_its_time(stand_in: Releases) -> None:
    router = stand_in.router
    saved = router.run(f"cat {CRONTAB}")
    logged = MOVED.partition(" /")[2]
    try:
        # The image's own line logs what the sync says; one moved to
        # another time is the only one after a new slot's first boot.
        assert router.run(f"grep -c '/{logged}$' {CRONTAB}") == "1"
        router.run(f"sed -i '/orbyt-sync/d' {CRONTAB} && echo '{MOVED}' >>{CRONTAB}")
        router.run(f"sh {SYNC_DEFAULTS}")
        lines = router.run(f"grep orbyt-sync {CRONTAB}").splitlines()
        assert lines == [MOVED], lines
    finally:
        router.run(f"cat > {CRONTAB} <<'EOF'\n{saved}\nEOF")


@spec(CAPABILITY, "The local repository in the web interface", "Upgrade from the page")
def test_an_upgrade_from_the_page(
    stand_in: Releases, data_disk: Disk, release_keys: Keys | None
) -> None:
    del data_disk  # the local repository's place
    router = stand_in.router
    stand_in.synced()
    running = slot(router)
    checked = page_answer(router, LUCI_ORBYT, "release_check", timeout=CHECK_TIMEOUT)
    assert checked["ok"] is True, checked
    previous_boot = router.boot_id()
    assert page_answer(router, LUCI_ORBYT, "release_upgrade", {"keep": True}) == {
        "ok": True
    }
    router.wait_rebooted(previous_boot, timeout=UPGRADE_TIMEOUT)
    stand_in.online.reconnected()
    wait_mounted(router)
    assert slot(router) == other(running)
    # Confirmed after its trial: the upgrade booted it on trial.
    router.wait_logged(
        f"slot {other(running)} passed its trial boot and is confirmed",
        by="orbyt-healthcheck",
        timeout=CONFIRM_TIMEOUT,
        every=2,
    )
    # The sandbox's CA and the session's release keys are no
    # configuration of the router's, and the upgrade kept neither: the
    # module's later syncs need both again, as after a drill's upgrade.
    trust_ca(router, stand_in.online.network.layout.pki)
    if release_keys is not None:
        trust_keys(router, release_keys)


@spec(
    CAPABILITY,
    "A release current only when complete and verified",
    "Power cut right after a sync",
)
def test_a_release_survives_a_power_cut(
    stand_in: Releases, data_disk: Disk, board: Board
) -> None:
    """The module's last test: the router recovers from a power cut."""
    del data_disk  # the local repository's place
    router = stand_in.router
    stand_in.synced()
    tag = stand_in.publish()
    ok, said = stand_in.sync()
    assert ok, said
    router.disconnect()
    router.emulator.power_cut()
    router.emulator.power_on()
    router.wait_ready()
    stand_in.online.reconnected()
    wait_mounted(router)
    assert stand_in.current() == tag
    # The sums in a file first: a helper that failed must not leave
    # sha256sum nothing to check, and so nothing to fail.
    checked = router.run(
        "/usr/libexec/orbyt-sync/manifest checksums"
        f" {LOCAL}/current/manifest.json {board.device}"
        f" >{SUMS} && cd {LOCAL}/current"
        f" && sha256sum -c {SUMS} 2>&1; echo exit=$?",
        timeout=120,
    )
    assert checked.endswith("exit=0"), checked
