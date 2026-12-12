"""release/publishing: the boards' signed builds become a release.

The release names its sources.

scripts/release-publish.sh assembles the session's signed build
(conftest), as the sign job hands it on (board-model D10); its upload is
judged by what it hands to gh, a stand-in on PATH
(orbyt_tests.model.github) that records its arguments and answers for
the branch it publishes from. The workflow checks read
.github/workflows/build.yml.
"""

import os
import re
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import pytest
import yaml

from orbyt_tests import spec
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.github import REPOSITORY, Repository, install
from orbyt_tests.model.keys import RELEASE
from orbyt_tests.model.outputs import (
    MANIFEST_FILE,
    RELEASE_FILE,
    Manifest,
    Release,
    Stamp,
    sha256,
)
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.trees import linked_copy, replace

if TYPE_CHECKING:
    from collections.abc import Sequence

    from orbyt_tests.model.boards import Board

CAPABILITY = "release/publishing"
PUBLISH = REPO_DIR / "scripts" / "release-publish.sh"
BUILD = REPO_DIR / ".github" / "workflows" / "build.yml"
LOCK = REPO_DIR / "upstream.lock"
FACTORY = "-factory.img.gz"
UPGRADE = "-sysupgrade.tar.gz"
KMODS = "targets/packages/packages.adb"
# The commit the builds an upload publishes name, clean, and another one
# their branch moved to; the branch a run publishes from.
BUILT = "c" * 40
NEWER = "d" * 40
MAIN_REF = "refs/heads/main"
BUMP_REF = "refs/heads/bump/2026-12-14"
# The channel each branch publishes.
PUBLISHES = frozendict({MAIN_REF: "stable", BUMP_REF: "candidate"})
# The session's build signed as a bump branch's candidate.
CANDIDATE = Stamp(channel="candidate", sequence=RELEASE.sequence)
# Files of commits that run no build (build.yml's paths): documentation,
# a document renamed among them.
DOCUMENTATION = (
    {"filename": "docs/ci.md"},
    {"filename": "openspec/changes/a-change/tasks.md"},
    {"filename": "README.md"},
    {"filename": "docs/release-flow.md", "previous_filename": "docs/releases.md"},
)


@dataclass(frozen=True, slots=True)
class Branch:
    """The branch a run publishes from.

    Its head, and how it compares with the commit built.
    """

    head: str = BUILT
    status: str = "ahead"
    files: tuple[dict[str, str], ...] = ()


# A branch whose head is the commit built.
CURRENT = Branch()


def _publish(  # noqa: PLR0913 # the builds, the release, and the run's own circumstances
    signed: Path,
    release: Path,
    *options: str,
    gh: Path | None = None,
    every_board: bool = False,
    branch: Branch = CURRENT,
    ref: str = MAIN_REF,
) -> subprocess.CompletedProcess[str]:
    """Run release-publish.sh on ``signed``'s boards or on every board.

    ``every_board`` leaves ``--boards`` out, for the script's default of
    every board; with ``gh``, the stand-in's directory goes first on
    PATH, and it answers for ``branch`` as the branch ``ref`` the run
    publishes from, as the run's environment names it, not CI's own.
    """
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("GITHUB_")
    }
    if gh is not None:
        repository = Repository(heads={ref.removeprefix("refs/heads/"): branch.head})
        repository.compared(BUILT, branch.head, branch.status, list(branch.files))
        install(gh, repository)
        environment["PATH"] = f"{gh}{os.pathsep}{environment['PATH']}"
        environment |= {"GITHUB_REF": ref, "GITHUB_REPOSITORY": REPOSITORY}
    held = ",".join(sorted(path.name for path in signed.iterdir()))
    boards = () if every_board else ("--boards", held)
    return subprocess.run(
        [PUBLISH, signed, release, *boards, *options],
        capture_output=True,
        encoding="utf-8",
        check=False,
        env=environment,
    )


@pytest.fixture
def gh(tmp_path: Path) -> Path:
    """Return the stand-in gh's directory, where _publish puts it."""
    return tmp_path / "bin"


def _built(signed: Path, target: Path, **fields: object) -> Path:
    """Copy the boards' signed builds in ``signed`` to ``target``.

    Their manifests are changed: each names the commit BUILT, clean, and
    ``fields`` as given.
    """
    linked_copy(signed, target)
    for manifest in target.glob(f"*/{MANIFEST_FILE}"):
        content = read_json(manifest, Manifest)
        write_json(manifest, content.model_copy(update={"commit": BUILT, **fields}))
    return target


def _gh_args(gh: Path) -> Sequence[str]:
    return (gh / "gh.args").read_text(encoding="utf-8").splitlines()


@spec(CAPABILITY, "Publish after signing and drill", "Inspect Release contents")
def test_release_contents(board: Board, signed_boards: Path, tmp_path: Path) -> None:
    release = tmp_path / "release"
    assert _publish(signed_boards, release).returncode == 0
    info = read_json(release / RELEASE_FILE, Release)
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
    sums = subprocess.run(
        ["sha256sum", "--check", "SHA256SUMS"],
        cwd=release,
        capture_output=True,
        check=False,
    )
    assert sums.returncode == 0
    # The kmods in the repository depend on the kernel the manifest
    # names.
    manifest = read_json(release / f"{device}-{MANIFEST_FILE}", Manifest)
    with tarfile.open(release / f"{device}-repo.tar") as repo:
        repo.extract(KMODS, tmp_path / "repo", filter="data")
    index = subprocess.run(
        ["apk", "adbdump", tmp_path / "repo" / KMODS],
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout
    kernels = set(re.findall(r"kernel=([^\s\"']+)", index))
    assert kernels
    assert all(manifest.vermagic in kernel for kernel in kernels), kernels


@spec(CAPABILITY, "Publish after signing and drill", "Upgrade drill fails")
@pytest.mark.parametrize(
    ("results", "passes"),
    [
        (("success", "success", "success"), True),
        # Signing did not run, so neither did any drill: a pull request.
        (("success", "skipped", "skipped"), True),
        (("success", "success", "failure"), False),
        (("success", "success", "cancelled"), False),
        # A failed or rejected signing skips the drills.
        (("success", "failure", "skipped"), False),
        (("failure", "skipped", "skipped"), False),
    ],
)
def test_nothing_is_published_without_the_drill(
    results: tuple[str, str, str], *, passes: bool
) -> None:
    jobs = cast("dict[str, Any]", yaml.safe_load(BUILD.read_text(encoding="utf-8")))[
        "jobs"
    ]
    # publish runs only after every board's drill and the check
    # succeeded (no always() or failure()).
    assert jobs["publish"]["needs"] == ["drill", "upgrade-drill"]
    assert "if" not in jobs["publish"]
    assert "--upload" in jobs["publish"]["steps"][-1]["run"]
    assert "sign" in jobs["drill"]["needs"]
    # The check main's rules require judges the results of the jobs it
    # needs.
    check = jobs["upgrade-drill"]
    assert check["needs"] == ["system-test", "sign", "drill"]
    assert check["if"] == "always()"
    (step,) = [step for step in check["steps"] if "run" in step]
    names = ("SYSTEM_TEST", "SIGN", "DRILL")
    assert set(names) <= set(step["env"])
    assert '"$SYSTEM_TEST" "$SIGN" "$DRILL"' in step["run"]
    result = subprocess.run(
        [REPO_DIR / "scripts" / "drill-check.sh", *results],
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) == passes


@spec(CAPABILITY, "Candidates from bump PRs, stable releases from main", "PR build")
def test_a_bump_is_a_candidate(signed_boards: Path, tmp_path: Path, gh: Path) -> None:
    release = tmp_path / "release"
    signed = _built(signed_boards, tmp_path / "signed", release=CANDIDATE)
    result = _publish(signed, release, "--upload", gh=gh, ref=BUMP_REF)
    assert result.returncode == 0, result.stderr
    info = read_json(release / RELEASE_FILE, Release)
    assert info.prerelease
    assert info.tag.endswith(f"-{CANDIDATE.sequence}")
    args = _gh_args(gh)
    assert args[:2] == ["release", "create"]
    assert {"--prerelease", "--latest=false"} <= set(args)
    # What the release is, its manifests say, as the sign job signed
    # them (release/signing): the publish step names nothing of it.
    publish = yaml.safe_load(BUILD.read_text(encoding="utf-8"))["jobs"]["publish"]
    assert "--prerelease" not in publish["steps"][-1]["run"]
    assert "--upload" in publish["steps"][-1]["run"]


@spec(
    CAPABILITY,
    "Candidates from bump PRs, stable releases from main",
    "Post-merge build",
)
def test_main_is_a_stable_release(
    board: Board, signed_boards: Path, tmp_path: Path, gh: Path
) -> None:
    release = tmp_path / "release"
    signed = _built(signed_boards, tmp_path / "signed")
    result = _publish(signed, release, "--upload", gh=gh)
    assert result.returncode == 0, result.stderr
    info = read_json(release / RELEASE_FILE, Release)
    assert not info.prerelease
    assert info.tag.endswith(f"-{RELEASE.sequence}")
    args = _gh_args(gh)
    assert "--latest" in args
    assert "--prerelease" not in args
    uploaded = {Path(arg).name for arg in args if arg.startswith(str(release))}
    assert f"{board.device}-repo.tar" in uploaded
    assert RELEASE_FILE not in uploaded


@spec(
    CAPABILITY,
    "A Release as its builds were signed",
    "A release signed for another branch",
)
@pytest.mark.parametrize(
    ("ref", "signed_as"),
    [
        pytest.param(MAIN_REF, CANDIDATE, id="a candidate from main"),
        pytest.param(BUMP_REF, RELEASE, id="stable from a bump branch"),
    ],
)
def test_a_release_signed_for_another_branch_is_not_published(
    signed_boards: Path, tmp_path: Path, gh: Path, ref: str, signed_as: Stamp
) -> None:
    signed = _built(signed_boards, tmp_path / "signed", release=signed_as)
    result = _publish(signed, tmp_path / "release", "--upload", gh=gh, ref=ref)
    assert result.returncode != 0
    branch = ref.removeprefix("refs/heads/")
    assert (
        f"{branch} publishes {PUBLISHES[ref]} releases, and its builds are signed"
        f" as {signed_as.channel}" in result.stderr
    )
    assert not (gh / "gh.args").exists()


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
    board: Board, signed_repo: Path, tmp_path: Path, gh: Path
) -> None:
    newer = Stamp(channel=RELEASE.channel, sequence=RELEASE.sequence + 1)
    signed = _beside(board, signed_repo, tmp_path / "signed", release=newer)
    result = _publish(signed, tmp_path / "release", "--upload", gh=gh)
    assert result.returncode != 0
    assert "were signed as different releases" in result.stderr
    assert not (tmp_path / "release").exists()
    assert not (gh / "gh.args").exists()


@spec(CAPABILITY, "A Release as its builds were signed", "Builds signed as no release")
def test_builds_signed_as_no_release_are_not_published(
    signed_boards: Path, tmp_path: Path, gh: Path
) -> None:
    signed = _built(signed_boards, tmp_path / "signed", release=None)
    result = _publish(signed, tmp_path / "release", "--upload", gh=gh)
    assert result.returncode != 0
    assert "names no release" in result.stderr
    assert not (tmp_path / "release").exists()
    assert not (gh / "gh.args").exists()


@spec(CAPABILITY, "Publish after signing and drill", "A board missing")
def test_a_release_carries_every_board(
    board: Board, signed_boards: Path, tmp_path: Path, gh: Path
) -> None:
    # The session has this board's build alone, and boards/ describes
    # more.
    others = sorted(other.id for other in load_all() if other.id != board.id)
    assert others
    result = _publish(
        signed_boards, tmp_path / "release", "--upload", gh=gh, every_board=True
    )
    assert result.returncode != 0
    asked = " ".join(sorted(other.id for other in load_all()))
    assert (
        f"the release is of {asked}, but {signed_boards} holds the builds of {board.id}"
        in (result.stderr)
    )
    assert not (tmp_path / "release").exists()
    assert not (gh / "gh.args").exists()


@spec(CAPABILITY, "Artifacts come from one build", "Artifacts mixed from two builds")
def test_two_builds_are_not_mixed(
    board: Board, signed_repo: Path, tmp_path: Path, gh: Path
) -> None:
    mixed = tmp_path / "mixed"
    linked_copy(signed_repo, mixed / board.id)
    (upgrade,) = (mixed / board.id / "targets").glob(f"*{UPGRADE}")
    replace(upgrade, upgrade.read_bytes() + b"another build")
    result = _publish(mixed, tmp_path / "release", "--upload", gh=gh)
    assert result.returncode != 0
    assert "not all from the build" in result.stderr
    assert not (tmp_path / "release").exists()
    assert not (gh / "gh.args").exists()


@spec(CAPABILITY, "Traceable release notes", "View release notes")
def test_release_notes_name_the_sources(
    signed_repo: Path, signed_boards: Path, tmp_path: Path
) -> None:
    release = tmp_path / "release"
    assert _publish(signed_boards, release).returncode == 0
    notes = read_json(release / RELEASE_FILE, Release).notes
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            assert line.split()[2] in notes
    assert read_json(signed_repo / MANIFEST_FILE, Manifest).patches_sha256 in notes


@spec(
    CAPABILITY, "Artifacts come from one build", "Boards built from different sources"
)
@pytest.mark.parametrize(
    "field", ["upstream_lock_sha256", "patches_sha256", "openwrt_head"]
)
def test_boards_from_different_sources_are_not_mixed(
    board: Board, signed_repo: Path, tmp_path: Path, gh: Path, field: str
) -> None:
    # Beside the build under test, a build of another board from other
    # sources.
    source = "0" * len(getattr(read_json(signed_repo / MANIFEST_FILE, Manifest), field))
    signed = _beside(board, signed_repo, tmp_path / "signed", **{field: source})
    result = _publish(signed, tmp_path / "release", "--upload", gh=gh)
    assert result.returncode != 0
    assert f"were built from different sources: their {field} differs" in result.stderr
    assert not (tmp_path / "release").exists()
    assert not (gh / "gh.args").exists()


@spec(
    CAPABILITY,
    "Artifacts come from one build",
    "Boards built from different commits of this repository",
)
def test_boards_from_different_commits_are_not_mixed(
    board: Board, signed_repo: Path, tmp_path: Path, gh: Path
) -> None:
    signed = _beside(board, signed_repo, tmp_path / "signed", commit=NEWER)
    result = _publish(signed, tmp_path / "release", "--upload", gh=gh)
    assert result.returncode != 0
    assert "were built from different sources: their commit differs" in result.stderr
    assert not (tmp_path / "release").exists()
    assert not (gh / "gh.args").exists()


@spec(CAPABILITY, "Traceable release notes", "A lock that is not the builds'")
def test_a_lock_that_is_not_the_builds_is_refused(
    signed_boards: Path, tmp_path: Path, gh: Path
) -> None:
    signed = _built(signed_boards, tmp_path / "signed", upstream_lock_sha256="0" * 64)
    result = _publish(signed, tmp_path / "release", "--upload", gh=gh)
    assert result.returncode != 0
    assert f"{LOCK} is not the upstream.lock the builds were made from" in result.stderr
    assert not (tmp_path / "release").exists()
    assert not (gh / "gh.args").exists()


@spec(CAPABILITY, "Traceable release notes", "The lock of the commit built")
def test_the_notes_name_the_lock_of_the_commit_built(
    signed_boards: Path, tmp_path: Path
) -> None:
    # The publish job runs main's code (release/signing) and names the
    # lock of the commit the run built: a bump branch's moved one.
    publish = yaml.safe_load(BUILD.read_text(encoding="utf-8"))["jobs"]["publish"]
    built = next(step for step in publish["steps"] if step.get("with", {}).get("path"))
    assert built["with"]["sparse-checkout"] == "upstream.lock"
    assert "ref" not in built["with"]
    assert (
        f"--lock {built['with']['path']}/upstream.lock" in publish["steps"][-1]["run"]
    )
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
    signed = _built(
        signed_boards, tmp_path / "signed", upstream_lock_sha256=sha256(lock)
    )
    release = tmp_path / "release"
    result = _publish(signed, release, "--lock", str(lock))
    assert result.returncode == 0, result.stderr
    assert f"- luci `{moved}`" in read_json(release / RELEASE_FILE, Release).notes


@spec(
    CAPABILITY,
    "A Release from a current commit alone",
    "A run its branch has moved past",
)
@pytest.mark.parametrize(
    ("status", "files"),
    [
        pytest.param(
            "ahead", [*DOCUMENTATION, {"filename": "scripts/build.sh"}], id="a script"
        ),
        pytest.param(
            "ahead",
            [{"filename": "docs/build.md", "previous_filename": "scripts/build.sh"}],
            id="a script renamed into the documentation",
        ),
        # GitHub lists 300 files at most: the rest may hold code.
        pytest.param(
            "ahead", [{"filename": f"docs/{n}.md"} for n in range(300)], id="300 files"
        ),
        pytest.param(
            "diverged", DOCUMENTATION, id="a head that does not descend from it"
        ),
    ],
)
def test_a_run_its_branch_moved_past_does_not_publish(
    signed_boards: Path,
    tmp_path: Path,
    gh: Path,
    status: str,
    files: list[dict[str, str]],
) -> None:
    signed = _built(signed_boards, tmp_path / "signed")
    result = _publish(
        signed,
        tmp_path / "release",
        "--upload",
        gh=gh,
        branch=Branch(NEWER, status, tuple(files)),
    )
    assert result.returncode != 0
    assert f"main has moved from {BUILT} to {NEWER}" in result.stderr
    assert not (gh / "gh.args").exists()


@spec(
    CAPABILITY,
    "A Release from a current commit alone",
    "A branch moved by documentation only",
)
def test_a_branch_moved_by_documentation_only_publishes(
    signed_boards: Path, tmp_path: Path, gh: Path
) -> None:
    signed = _built(signed_boards, tmp_path / "signed")
    result = _publish(
        signed,
        tmp_path / "release",
        "--upload",
        gh=gh,
        branch=Branch(NEWER, files=DOCUMENTATION),
    )
    assert result.returncode == 0, result.stderr
    args = _gh_args(gh)
    assert args[args.index("--target") + 1] == BUILT


@spec(CAPABILITY, "A Release from a current commit alone", "Tag of a Release")
def test_a_release_is_tagged_on_the_commit_built(
    signed_boards: Path, tmp_path: Path, gh: Path
) -> None:
    signed = _built(signed_boards, tmp_path / "signed")
    result = _publish(signed, tmp_path / "release", "--upload", gh=gh)
    assert result.returncode == 0, result.stderr
    args = _gh_args(gh)
    assert args[args.index("--target") + 1] == BUILT
