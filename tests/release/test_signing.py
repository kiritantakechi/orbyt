"""release/signing: a job of its own signs; devices trust its keys.

The job signs with keys only it sees; devices trust only those keys.

The workflow checks read .github/workflows, and run the sign job's
script with a stand-in nix that records what it would sign. Signing runs
scripts/release-sign.sh, the script the sign job runs, with the
session's release keys; the router trusts those keys (conftest), as a
release image trusts the production ones.
"""

import re
import shutil
import subprocess
from typing import TYPE_CHECKING, Any, cast

import pytest
import yaml

from orbyt_tests import spec
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.keys import APK_KEYS, FIRMWARE_KEYS, RELEASE_SIGN, Keys, sign
from orbyt_tests.model.outputs import MANIFEST_FILE, Manifest, Stamp, sha256
from orbyt_tests.model.repository import FEED_DIR, REPO_DIR
from orbyt_tests.model.trees import linked_copy, replace
from orbyt_tests.sandbox.oci import extract_root

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.outputs import EmulationSource

CAPABILITY = "release/signing"
WORKFLOWS = REPO_DIR / ".github" / "workflows"
KEYRING = FEED_DIR / "utils" / "orbyt-keyring" / "files"
SECRETS = ("RELEASE_APK_KEY", "RELEASE_FW_KEY")
ENVIRONMENT = "release-signing"
INDEX = "targets/packages/packages.adb"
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
# The code the sign job runs: main's, a bump branch's run included
# (release-chain-hardening D2).
MAIN_CODE = "${{ github.ref == 'refs/heads/main' && github.sha || 'refs/heads/main' }}"
# The release each run's builds are signed as: main's stable, a bump
# branch's candidates, in the order of their runs
# (release-chain-hardening D5).
CHANNEL = "${{ github.ref == 'refs/heads/main' && 'stable' || 'candidate' }}"


def _jobs() -> dict[str, tuple[str, dict[str, Any]]]:
    """Return every job of every workflow, by workflow/job name."""
    jobs = {}
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        definition = cast(
            "dict[str, Any]", yaml.safe_load(workflow.read_text(encoding="utf-8"))
        )
        for name, job in definition["jobs"].items():
            jobs[f"{workflow.stem}/{name}"] = (yaml.safe_dump(job), job)
    return jobs


@spec(CAPABILITY, "Build and signing are isolated", "Check build job permissions")
def test_only_the_sign_job_sees_the_keys() -> None:
    jobs = _jobs()
    holders = {
        name for name, (text, _) in jobs.items() if any(s in text for s in SECRETS)
    }
    assert holders == {"build/sign"}
    environments = {name for name, (_, job) in jobs.items() if job.get("environment")}
    assert environments == {"build/sign"}
    assert jobs["build/sign"][1]["environment"] == ENVIRONMENT
    # No job that builds or tests reads a secret at all.
    for name in ("build/host-toolchain", "build/firmware", "build/system-test"):
        assert "secrets." not in jobs[name][0], name


@spec(CAPABILITY, "Build and signing are isolated", "Check what the signing job runs")
def test_the_sign_job_runs_only_the_signing_tools() -> None:
    steps = _jobs()["build/sign"][1]["steps"]
    actions = {step["uses"].split("@")[0] for step in steps if "uses" in step}
    assert actions <= SIGN_ACTIONS
    commands = [step["run"] for step in steps if "run" in step]
    assert len(commands) == 1
    assert "nix run .#sign-tools -- scripts/release-sign.sh" in commands[0]
    for builds in ("just", "make", "build.sh", "nix develop", "nix build"):
        assert builds not in commands[0], builds


@spec(CAPABILITY, "Build and signing are isolated", "A bump branch's signing code")
def test_signing_runs_main_s_code() -> None:
    # Publishing, whose token writes releases, as well.
    jobs = _jobs()
    for name in ("build/sign", "build/publish"):
        # Its first step checks main out: every action and script it
        # runs comes from there.
        checkout, *_ = jobs[name][1]["steps"]
        assert checkout["uses"].startswith("actions/checkout@"), name
        assert checkout["with"]["ref"] == MAIN_CODE, name


def _sign_step() -> dict[str, Any]:
    (step,) = [step for step in _jobs()["build/sign"][1]["steps"] if "run" in step]
    return cast("dict[str, Any]", step)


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
    assert read_json(signed / MANIFEST_FILE, Manifest).release == release
    assert read_json(build_output / MANIFEST_FILE, Manifest).release is None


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
    result = subprocess.run(
        [
            *(RELEASE_SIGN, build_output, tmp_path / "signed"),
            *("--board", read_json(build_output / MANIFEST_FILE, Manifest).board),
            *("--channel", channel, "--sequence", sequence),
            *("--apk-key", release_keys.apk, "--fw-key", release_keys.firmware),
            *("--keyring", release_keys.keyring),
        ],
        capture_output=True,
        encoding="utf-8",
        check=False,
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
    replace(changed / INDEX, (changed / INDEX).read_bytes() + b"\0")
    with pytest.raises(
        subprocess.CalledProcessError, match=re.escape("do not match manifest.json")
    ):
        sign(changed, tmp_path / "signed", release_keys)
    assert not (tmp_path / "signed").exists()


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
    (step,) = [step for step in _jobs()["build/sign"][1]["steps"] if "run" in step]
    assert "board=${build##*/firmware-unsigned-}" in step["run"]
    assert '--board "$board"' in step["run"]
    build = linked_copy(build_output, tmp_path / "build")
    manifest = read_json(build / MANIFEST_FILE, Manifest)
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
    shutil.copy(build_output / INDEX, outside)
    before = outside.read_bytes()
    build = linked_copy(build_output, tmp_path / "build")
    manifest = read_json(build / MANIFEST_FILE, Manifest)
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
    listed = read_json(build_output / MANIFEST_FILE, Manifest).files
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
    assert _is_verified(router, signed_repo / INDEX)
    listed = router.run(
        f"apk --repositories-file /dev/null --repository {ON_ROUTER} search kmod-"
    )
    assert "kmod-" in listed


@spec(CAPABILITY, "Devices trust only release keys", "Check trust anchors in the image")
def test_the_image_trusts_only_the_release_keys(
    emulation_dir: Path, emulation_source: EmulationSource, tmp_path: Path
) -> None:
    if emulation_source.build.name != "ci":
        pytest.skip(
            "only the release build (ci profile) carries the release keys"
            " (r4s-release-pipeline D1)"
        )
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
        router, other.sign_index(signed_repo / INDEX, tmp_path / "other.adb")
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
    assert _is_verified(router, signed_repo / INDEX)
    assert _is_verified(
        router, new.sign_index(signed_repo / INDEX, tmp_path / "new.adb")
    )
    del release_keys  # the old key, trusted since boot
