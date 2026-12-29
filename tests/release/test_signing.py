"""release/signing: a job of its own signs; devices trust its keys.

The job signs with keys only it sees; devices trust only those keys.

The workflow checks read .github/workflows, and run the sign job's
script with a stand-in nix that records what it would sign. Signing runs
scripts/release-sign.sh, the script the sign job runs, with the
session's release keys; the router trusts those keys (conftest), as a
release image trusts the production ones.
"""

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.paths import scratch
from orbyt_tests.model import process
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.builds import read_manifest
from orbyt_tests.model.data import JSONObject, write_json
from orbyt_tests.model.keys import APK_KEYS, FIRMWARE_KEYS, RELEASE_SIGN, Keys, sign
from orbyt_tests.model.outputs import KMODS_INDEX, MANIFEST_FILE, Stamp, sha256
from orbyt_tests.model.repository import FEED_DIR
from orbyt_tests.model.trees import linked_copy, replace
from orbyt_tests.model.workflows import Workflow, all_jobs
from orbyt_tests.sandbox.oci import extract_root

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.outputs import EmulationSource

CAPABILITY = "release/signing"
KEYRING = FEED_DIR / "utils" / "orbyt-keyring" / "files"
SECRETS = ("RELEASE_APK_KEY", "RELEASE_FW_KEY")
ENVIRONMENT = "release-signing"
FACTORY = "-factory.img.gz"
UPGRADE = "-sysupgrade.tar.gz"
ON_ROUTER = scratch("packages.adb")
# The only actions the sign job may use: the checkout, the pinned Nix
# and the artifacts.
SIGN_ACTIONS = frozenset(
    {"actions/checkout", "./.github/actions/nix"}
    | {f"actions/{verb}-artifact" for verb in ("download", "upload")}
)
# A board of boards/.
BOARD = load_all()[0].id
# What signing adds to a build's files.
SIGNING = frozenset({MANIFEST_FILE, f"{MANIFEST_FILE}.sig", "SHA256SUMS"})
# Git ref checked out by the sign job: always main, including on bump
# branch runs.
MAIN_CODE = "${{ github.ref == 'refs/heads/main' && github.sha || 'refs/heads/main' }}"
# Release channel assigned to each signed build: stable on main,
# candidate on bump branches, ordered by run sequence.
CHANNEL = "${{ github.ref == 'refs/heads/main' && 'stable' || 'candidate' }}"


@spec(CAPABILITY, "Build and signing are isolated", "Check build job permissions")
def test_only_the_sign_job_sees_the_keys() -> None:
    jobs = all_jobs()
    holders = {
        name
        for name, job in jobs.items()
        if any(secret in job.text for secret in SECRETS)
    }
    assert holders == {"build/sign"}
    environments = {
        name for name, job in jobs.items() if "environment" in job.definition
    }
    assert environments == {"build/sign"}
    assert jobs["build/sign"].definition["environment"] == ENVIRONMENT
    # No job that builds or tests reads a secret at all, nor is it
    # handed any by the workflow that calls it.
    for workflow in ("host", "firmware", "system-test"):
        for name, job in Workflow.load(workflow).jobs.items():
            assert "secrets." not in job.text, (workflow, name)
    callers = [job for job in jobs.values() if job.called is not None]
    assert callers
    assert all("secrets" not in job.definition for job in callers)


def _sign_step() -> JSONObject:
    """Return the one step of the sign job that runs a command."""
    steps = Workflow.load("build").jobs["sign"].own_steps
    (step,) = [step for step in steps if "run" in step]
    return step


@spec(CAPABILITY, "Build and signing are isolated", "Check what the signing job runs")
def test_the_sign_job_runs_only_the_signing_tools() -> None:
    sign = Workflow.load("build").jobs["sign"]
    actions = {step["uses"].split("@")[0] for step in sign.own_steps if "uses" in step}
    assert actions <= SIGN_ACTIONS
    command = _sign_step()["run"]
    assert "nix run .#sign-tools -- scripts/release-sign.sh" in command
    for builds in ("just", "make", "build.sh", "nix develop", "nix build"):
        assert builds not in command, builds


@spec(CAPABILITY, "Build and signing are isolated", "A bump branch's signing code")
def test_signing_runs_main_s_code() -> None:
    # Publishing, whose token writes releases, as well.
    jobs = Workflow.load("build").jobs
    for name in ("sign", "publish"):
        # Its first step checks main out: every action and script it
        # runs comes from there.
        checkout, *_ = jobs[name].own_steps
        assert checkout["uses"].startswith("actions/checkout@"), name
        assert checkout["with"]["ref"] == MAIN_CODE, name


@spec(CAPABILITY, "Each build signed as a release", "Signed manifest")
def test_a_signed_manifest_names_its_release(
    build_output: Path, release_keys: Keys, tmp_path: Path
) -> None:
    step = _sign_step()
    assert step["env"]["CHANNEL"] == CHANNEL
    assert '--channel "$CHANNEL" --sequence "$GITHUB_RUN_NUMBER"' in step["run"]
    release = Stamp(channel="candidate", sequence=7)
    signed = sign(
        linked_copy(build_output, tmp_path / "build"),
        tmp_path / "signed",
        release_keys,
        release=release,
    )
    # Signed with it: release-sign verified the signature of what it
    # wrote.
    assert read_manifest(signed).release == release
    assert read_manifest(build_output).release is None
    manifest = read_manifest(build_output)
    for index, malformed in enumerate(
        (
            {"commit": "not-a-40-hex-commit"},
            {"commit_date": "2026-12-999"},
            {"openwrt_head": "1234"},
            {"patches_sha256": "0" * 63},
            {"upstream_lock_sha256": "z" * 64},
            {"kernel_version": "../bad"},
        )
    ):
        broken = linked_copy(build_output, tmp_path / f"bad-{index}")
        write_json(broken / MANIFEST_FILE, manifest.model_copy(update=malformed))
        target = tmp_path / f"bad-signed-{index}"
        with pytest.raises(
            subprocess.CalledProcessError, match="lacks valid source provenance"
        ):
            sign(broken, target, release_keys, board=manifest.board, release=release)
        assert not target.exists()


@spec(CAPABILITY, "Each build signed as a release", "No release named")
@pytest.mark.parametrize(
    ("asked", "refusal"),
    [
        (("nightly", "7"), "the channel is stable or candidate"),
        (("stable", "0"), "the sequence is a whole number from 1"),
        (("stable", "07"), "the sequence is a whole number from 1"),
        (("stable", "7a"), "the sequence is a whole number from 1"),
        (("stable", ""), "usage: release-sign"),
    ],
)
def test_nothing_is_signed_as_no_release(
    build_output: Path,
    release_keys: Keys,
    tmp_path: Path,
    asked: tuple[str, str],
    refusal: str,
) -> None:
    channel, sequence = asked
    result = process.result(
        *(RELEASE_SIGN, build_output, tmp_path / "signed"),
        *("--board", read_manifest(build_output).board),
        *("--channel", channel, "--sequence", sequence),
        *("--apk-key", release_keys.apk, "--fw-key", release_keys.firmware),
        *("--keyring", release_keys.keyring),
    )
    assert result.returncode != 0
    assert refusal in result.stderr, result.stderr
    assert not (tmp_path / "signed").exists()


@spec(
    CAPABILITY,
    "Indexes and images signed once verified",
    "Artifact does not match the manifest",
)
def test_a_changed_artifact_is_not_signed(
    build_output: Path, release_keys: Keys, tmp_path: Path
) -> None:
    changed = linked_copy(build_output, tmp_path / "build")
    replace(changed / KMODS_INDEX, (changed / KMODS_INDEX).read_bytes() + b"\0")
    with pytest.raises(subprocess.CalledProcessError, match="are not those"):
        sign(changed, tmp_path / "signed", release_keys)
    assert not (tmp_path / "signed").exists()


def _image(build: Path, kind: str) -> str:
    """Return the path of the one image of ``kind`` a build lists."""
    (image,) = (name for name in read_manifest(build).files if name.endswith(kind))
    return image


@spec(
    CAPABILITY,
    "Indexes and images signed once verified",
    "An upgrade image without metadata",
)
def test_an_upgrade_image_without_metadata_stops_the_signing(
    build_output: Path, release_keys: Keys, tmp_path: Path
) -> None:
    build = linked_copy(build_output, tmp_path / "build")
    upgrade = _image(build, UPGRADE)
    replace(build / upgrade, b"an archive fwtool reads nothing in")
    manifest = read_manifest(build)
    files = manifest.files | {upgrade: sha256(build / upgrade)}
    write_json(build / MANIFEST_FILE, manifest.model_copy(update={"files": files}))
    with pytest.raises(subprocess.CalledProcessError, match="has no metadata"):
        sign(build, tmp_path / "signed", release_keys)
    assert not (tmp_path / "signed").exists()


@spec(CAPABILITY, "Indexes and images signed once verified", "The factory image")
def test_the_signed_manifest_vouches_for_the_factory_image(
    build_output: Path, signed_repo: Path
) -> None:
    # As it was built, where the upgrade image has gained its signature.
    built, signed = (
        read_manifest(build).files for build in (build_output, signed_repo)
    )
    factory, upgrade = (_image(build_output, kind) for kind in (FACTORY, UPGRADE))
    assert signed[factory] == built[factory] == sha256(signed_repo / factory)
    assert signed[upgrade] != built[upgrade]


@spec(CAPABILITY, "Only its board's listed files signed", "A build of another board")
@pytest.mark.parametrize(
    ("board", "named"),
    [
        pytest.param("..", BOARD, id="artifact of no board"),
        pytest.param(BOARD, f"../{BOARD}", id="manifest of another board"),
    ],
)
def test_a_build_is_signed_only_as_its_artifact_s_board(
    build_output: Path, release_keys: Keys, tmp_path: Path, board: str, named: str
) -> None:
    # The sign job signs each artifact as the board it is named after.
    command = _sign_step()["run"]
    assert "board=${build##*/firmware-unsigned-}" in command
    assert '--board "$board"' in command
    build = linked_copy(build_output, tmp_path / "build")
    manifest = read_manifest(build)
    write_json(build / MANIFEST_FILE, manifest.model_copy(update={"board": named}))
    with pytest.raises(
        subprocess.CalledProcessError, match=r"no board|names another board"
    ):
        sign(build, tmp_path / "signed", release_keys, board)
    assert not (tmp_path / "signed").exists()


@spec(
    CAPABILITY,
    "Only its board's listed files signed",
    "Manifest that names a path outside the build",
)
@pytest.mark.parametrize(
    "name", ["../outside/packages.adb", "targets/../../outside/packages.adb"]
)
def test_a_file_out_of_the_build_is_not_signed(
    build_output: Path, release_keys: Keys, tmp_path: Path, name: str
) -> None:
    # A package index beside the build, which the manifest names with
    # its hash.
    outside = tmp_path / "outside" / "packages.adb"
    outside.parent.mkdir()
    shutil.copy(build_output / KMODS_INDEX, outside)
    before = outside.read_bytes()
    build = linked_copy(build_output, tmp_path / "build")
    manifest = read_manifest(build)
    files = manifest.files | {name: sha256(outside)}
    write_json(build / MANIFEST_FILE, manifest.model_copy(update={"files": files}))
    with pytest.raises(
        subprocess.CalledProcessError,
        match="lists a file that is no plain path inside its build",
    ):
        sign(build, tmp_path / "signed", release_keys)
    assert not (tmp_path / "signed").exists()
    assert outside.read_bytes() == before


@spec(
    CAPABILITY,
    "Only its board's listed files signed",
    "A file the manifest does not list",
)
def test_only_the_files_the_manifest_lists_are_signed(
    build_output: Path, release_keys: Keys, tmp_path: Path
) -> None:
    build = linked_copy(build_output, tmp_path / "build")
    (build / "targets" / "unlisted-factory.img.gz").write_bytes(b"unlisted")
    signed = sign(build, tmp_path / "signed", release_keys)
    listed = read_manifest(build_output).files
    held = {
        path.relative_to(signed).as_posix()
        for path in signed.rglob("*")
        if path.is_file()
    }
    assert held == listed.keys() | SIGNING


@spec(
    CAPABILITY,
    "Release keys made on the maintainer's workstation",
    "Keys made for a release",
)
def test_the_maintainer_s_keys_sign_a_release(
    build_output: Path, tmp_path: Path
) -> None:
    keys = Keys.by_maintainer(tmp_path / "made")
    # Signing verifies every signature with the keyring.
    build = linked_copy(build_output, tmp_path / "build")
    signed = sign(build, tmp_path / "signed", keys)
    assert (signed / f"{MANIFEST_FILE}.sig").is_file()
    # One key of each kind; devices know the firmware key by its
    # fingerprint.
    assert [key.name for key in (keys.keyring / FIRMWARE_KEYS).iterdir()] == [
        keys.fingerprint
    ]
    assert len(list((keys.keyring / APK_KEYS).iterdir())) == 1


def _is_verified(router: Router, index: Path) -> bool:
    """Return whether the router's apk trusts ``index``'s signature."""
    router.put(index, ON_ROUTER)
    return router.returncode(f"apk verify {ON_ROUTER}") == 0


@spec(CAPABILITY, "Indexes and images signed once verified", "Signed package index")
def test_the_router_reads_the_signed_index(router: Router, signed_repo: Path) -> None:
    # The router trusts the session's release keys alone (conftest).
    assert _is_verified(router, signed_repo / KMODS_INDEX)
    listed = router.run(
        f"apk --repositories-file /dev/null --repository {ON_ROUTER} search kmod-"
    )
    assert "kmod-" in listed


@spec(CAPABILITY, "Devices trust only release keys", "Check trust anchors in the image")
def test_the_image_trusts_only_the_release_keys(
    emulation_dir: Path, emulation_source: EmulationSource, tmp_path: Path
) -> None:
    if emulation_source.build.name != "ci":
        pytest.skip("only the release build (ci profile) carries the release keys")
    root = extract_root(emulation_dir / "disk.raw", tmp_path / "root")
    for anchors in (APK_KEYS, FIRMWARE_KEYS):
        present = sorted(key.name for key in (root / anchors).iterdir())
        released = sorted(key.name for key in (KEYRING / anchors).glob("*"))
        assert present == released, anchors


@spec(CAPABILITY, "Devices trust only release keys", "Index signed with another key")
def test_an_index_of_another_key_is_refused(
    router: Router, signed_repo: Path, tmp_path: Path
) -> None:
    other = Keys.make(tmp_path / "other", "other")
    assert not _is_verified(
        router, other.sign_index(signed_repo / KMODS_INDEX, tmp_path / "other.adb")
    )
    refused = router.run(
        f"apk --repositories-file /dev/null --repository {ON_ROUTER}"
        " search kmod- 2>&1 || true"
    )
    assert "UNTRUSTED" in refused


@spec(CAPABILITY, "Key rotation support", "Rotation transition period")
def test_old_and_new_keys_during_a_rotation(
    router: Router, signed_repo: Path, release_keys: Keys, tmp_path: Path
) -> None:
    # The image holds the old key (the session's) and the new one.
    new = Keys.make(tmp_path / "new", "new")
    for key in (new.keyring / APK_KEYS).iterdir():
        router.put(key, f"/{APK_KEYS}/{key.name}")
    assert _is_verified(router, signed_repo / KMODS_INDEX)
    assert _is_verified(
        router, new.sign_index(signed_repo / KMODS_INDEX, tmp_path / "new.adb")
    )
    del release_keys  # the old key, trusted since boot
