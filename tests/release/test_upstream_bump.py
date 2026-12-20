"""release/upstream-bump: the weekly bump of upstream.lock.

It is merged only after the upgrade drill.

scripts/upstream-bump.sh runs against local repositories standing in for
the upstreams of upstream.lock; scripts/patch.sh, with the BBRv3 patch
alone in its series, against one it does not apply to. The bump
workflow's step that opens the pull request runs in a clone of a local
repository standing in for GitHub's, with a gh that records its calls;
the drill check's step runs as build.yml has it. The drill tests (marked
drill) are what CI's upgrade-drill job runs with the production keys and
the latest stable release as the base; here, and in system-test, they
run with the session's keys and this build as the base.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
from typing import TYPE_CHECKING, cast

import pytest
import yaml

from orbyt_tests import spec
from orbyt_tests.device.state import differences
from orbyt_tests.model import git, process
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.data import JSONObject, read_json, write_json
from orbyt_tests.model.outputs import MANIFEST_FILE, Manifest
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from orbyt_tests.model.boards import Board
    from orbyt_tests.services.datapath import Online
    from orbyt_tests.services.drill import Drill

CAPABILITY = "release/upstream-bump"
# Every repository of the lock, in its order, and how each moves:
# weekly with the bump, or reviewed, by hand alone
# (release-chain-hardening D4).
BUMPS = frozendict(
    (columns[0], columns[4])
    for columns in map(
        str.split, (REPO_DIR / "upstream.lock").read_text(encoding="utf-8").splitlines()
    )
    if columns and not columns[0].startswith("#")
)
NAMES = tuple(BUMPS)
# The upstreams the weekly bump checks.
WEEKLY = tuple(name for name in NAMES if BUMPS[name] == "weekly")
BBR_PATCH = "patches/openwrt/0061-kernel-add-TCP-BBRv3-as-its-own-module-tcp_bbr3.patch"
DRILL_BASE = REPO_DIR / "scripts" / "drill-base.sh"
WORKFLOWS = REPO_DIR / ".github" / "workflows"
# The day a bump runs on, and so its branch.
DAY = "2026-10-26"
BRANCH = f"bump/{DAY}"
# The secret the bot pushes and opens the pull request with
# (bump-branch-runs D2).
PUSH_CREDENTIAL = "secrets.BUMP_PUSH_TOKEN"
# The condition that tells a bump pull request's run in build.yml, the
# same in every place that tests it (bump-branch-runs D3).
BUMP_PULL_REQUEST = (
    "github.event_name == 'pull_request' && startsWith(github.head_ref, 'bump/')"
)
# Stand-ins for the bump's step: a date of DAY, and a gh that records
# its calls in gh.calls, lists the pull requests that pulls holds, and
# creates none while refuse exists.
DATE = f"#!/bin/sh\necho {DAY}\n"
GH_PULL_REQUESTS = """#!/bin/sh
here=$(dirname "$0")
printf '%s\\n' "$*" >>"$here/gh.calls"
case "$1 $2" in
    "pr list") cat "$here/pulls" 2>/dev/null || true ;;
    "pr create") [ ! -e "$here/refuse" ] ;;
esac
"""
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


def _commit(repository: Path, message: str) -> str:
    """Add one commit to a working repository; return its SHA."""
    with (repository / "log").open("a", encoding="utf-8") as log:
        log.write(f"{message}\n")
    git.run(repository, "add", "log")
    git.run(repository, "commit", "-q", "-m", message)
    return git.run(repository, "rev-parse", "HEAD")


def _write_lock(tmp_path: Path, lock: Path, pinned: dict[str, str]) -> None:
    """Write a lock of the upstreams in ``tmp_path`` at ``pinned``.

    Each moves as upstream.lock's own entry does.
    """
    lines = []
    for name in NAMES:
        repository = tmp_path / name
        epoch = git.run(repository, "log", "-1", "--format=%ct", pinned[name])
        lines.append(f"{name} {repository} {pinned[name]} {epoch} {BUMPS[name]}")
    text = "# the upstreams\n" + "\n".join(lines) + "\n"
    lock.write_text(text, encoding="utf-8")


def _upstreams(tmp_path: Path, commits: int) -> tuple[Path, dict[str, str]]:
    """Make the upstreams with ``commits`` commits each.

    Return a lock of their first commits.
    """
    first = {}
    for name in NAMES:
        repository = tmp_path / name
        repository.mkdir()
        git.run(repository, "init", "-q", "-b", "main")
        first[name] = _commit(repository, f"{name} 1")
        for number in range(2, commits + 1):
            _commit(repository, f"{name} {number}")
    lock = tmp_path / "upstream.lock"
    _write_lock(tmp_path, lock, first)
    return lock, first


def _bump(
    lock: Path, description: Path, *options: str
) -> subprocess.CompletedProcess[str]:
    return process.result(
        REPO_DIR / "scripts" / "upstream-bump.sh",
        description,
        "--lock",
        lock,
        *options,
    )


def _entry(lock: Path, name: str) -> list[str]:
    """Return the lock's entry of ``name``, its columns."""
    return next(
        columns
        for columns in map(str.split, lock.read_text(encoding="utf-8").splitlines())
        if columns[:1] == [name]
    )


@spec(CAPABILITY, "A weekly PR when upstream has updates", "Upstream has updates")
def test_updates_make_a_pull_request(tmp_path: Path) -> None:
    lock, first = _upstreams(tmp_path, commits=3)
    description = tmp_path / "pull-request.md"
    assert _bump(lock, description).returncode == 0
    title, _, *body = description.read_text(encoding="utf-8").splitlines()
    assert title.startswith(f"upstream: bump {' '.join(WEEKLY)} (")
    text = "\n".join(body)
    for name in WEEKLY:
        head = git.run(tmp_path / name, "rev-parse", "HEAD")
        assert f"| {name} | `{first[name]}` | `{head}` |" in text
        assert f"{head[:7]} {name} 3" in text
        assert _entry(lock, name)[2:] == [
            head,
            git.run(tmp_path / name, "log", "-1", "--format=%ct"),
            "weekly",
        ]


@spec(
    CAPABILITY,
    "A weekly PR when upstream has updates",
    "A source that moves after a review alone",
)
def test_a_reviewed_source_moves_by_hand_alone(tmp_path: Path) -> None:
    lock, first = _upstreams(tmp_path, commits=3)
    # The lock's last source marked reviewed, as one that no one else
    # reviews would be.
    name = NAMES[-1]
    entry = " ".join(_entry(lock, name))
    text = lock.read_text(encoding="utf-8")
    reviewed = entry.removesuffix(f" {BUMPS[name]}") + " reviewed"
    lock.write_text(text.replace(entry, reviewed), encoding="utf-8")
    description = tmp_path / "pull-request.md"
    result = _bump(lock, description)
    assert result.returncode == 0, result.stderr
    assert _entry(lock, name)[2] == first[name]
    assert f"| {name} |" not in description.read_text(encoding="utf-8")
    assert f"{name} moves only after a review" in result.stderr
    # By hand, once its changes are reviewed: that source alone.
    moved = tmp_path / "moved.md"
    result = _bump(lock, moved, "--source", name)
    assert result.returncode == 0, result.stderr
    head = git.run(tmp_path / name, "rev-parse", "HEAD")
    assert _entry(lock, name)[2:] == [
        head,
        git.run(tmp_path / name, "log", "-1", "--format=%ct"),
        "reviewed",
    ]
    assert moved.read_text(encoding="utf-8").startswith(f"upstream: bump {name} (")
    # A lock entry that says neither stops the bump.
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text.replace(" reviewed", " sometimes"), encoding="utf-8")
    result = _bump(lock, tmp_path / "unknown.md")
    assert result.returncode != 0
    assert "neither weekly nor reviewed" in result.stderr


@spec(CAPABILITY, "A weekly PR when upstream has updates", "Upstream has no updates")
def test_no_updates_make_nothing(tmp_path: Path) -> None:
    lock, _ = _upstreams(tmp_path, commits=1)
    before = lock.read_text(encoding="utf-8")
    description = tmp_path / "pull-request.md"
    result = _bump(lock, description)
    assert result.returncode == 0
    assert "has not moved" in result.stderr
    assert not description.exists()
    assert lock.read_text(encoding="utf-8") == before


def _github(tmp_path: Path, *, branch_commits: int = 0) -> tuple[Path, Path]:
    """Make a GitHub stand-in repository and a clone of it.

    The clone has a moved lock. The stand-in's bump branch of the day
    exists when ``branch_commits`` makes commits on it, as the
    maintainer would. Return the stand-in and the clone.
    """
    origin = tmp_path / "origin.git"
    git.run(tmp_path, "init", "-q", "--bare", "-b", "main", origin.name)
    clone = tmp_path / "clone"
    git.run(tmp_path, "init", "-q", "-b", "main", clone.name)
    (clone / "upstream.lock").write_text("openwrt old\n", encoding="utf-8")
    git.run(clone, "add", "upstream.lock")
    git.run(clone, "commit", "-q", "-m", "main")
    git.run(clone, "remote", "add", "origin", str(origin))
    git.run(clone, "push", "-q", "origin", "main")
    if branch_commits:
        git.run(clone, "switch", "-q", "-c", BRANCH)
        for number in range(branch_commits):
            _commit(clone, f"maintainer {number}")
        git.run(clone, "push", "-q", "origin", BRANCH)
        git.run(clone, "switch", "-q", "main")
        git.run(clone, "branch", "-q", "-D", BRANCH)
    (clone / "upstream.lock").write_text("openwrt new\n", encoding="utf-8")
    return origin, clone


def _bump_steps() -> list[JSONObject]:
    return cast(
        "list[JSONObject]",
        yaml.safe_load((WORKFLOWS / "bump.yml").read_text(encoding="utf-8"))["jobs"][
            "bump"
        ]["steps"],
    )


def _open_pull_request(  # noqa: PLR0913 # each is one state of the repository or the bot
    tmp_path: Path,
    clone: Path,
    *,
    pulls: str = "",
    refused: bool = False,
    has_token: bool = True,
    moved: bool = True,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Run bump.yml's step that opens the pull request: bump-open.sh.

    Return its result and gh's calls.

    ``has_token`` says whether the secret BUMP_PUSH_TOKEN is set;
    ``moved`` whether upstream moved, so that there is a description.
    """
    (step,) = [
        step for step in _bump_steps() if step.get("name") == "Open the pull request"
    ]
    assert step["run"].endswith('just bump-open "$RUNNER_TEMP/pull-request.md"')
    runner = tmp_path / "runner"
    runner.mkdir()
    (runner / "pull-request.md").write_text(
        "upstream: bump openwrt\n\nthe commits\n" if moved else "", encoding="utf-8"
    )
    directory = tmp_path / "bin"
    directory.mkdir()
    for name, script in (("gh", GH_PULL_REQUESTS), ("date", DATE)):
        (directory / name).write_text(script, encoding="utf-8")
        (directory / name).chmod(0o755)
    (directory / "pulls").write_text(pulls, encoding="utf-8")
    if refused:
        (directory / "refuse").touch()
    result = process.result(
        REPO_DIR / "scripts" / "bump-open.sh",
        runner / "pull-request.md",
        cwd=clone,
        env={
            **os.environ,
            "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}",
            "RUNNER_TEMP": str(runner),
            "PUSH_TOKEN": "the secret" if has_token else "",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        },
    )
    calls = directory / "gh.calls"
    called = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return result, called


@spec(
    CAPABILITY,
    "A bump pushed with a token that starts workflows",
    "The PR cannot be opened",
)
def test_a_pull_request_that_cannot_be_opened_leaves_the_checks_running(
    tmp_path: Path,
) -> None:
    origin, clone = _github(tmp_path)
    result, calls = _open_pull_request(tmp_path, clone, refused=True)
    assert result.returncode != 0
    assert f"cannot open the pull request of {BRANCH}" in result.stderr
    # The branch is pushed with the new lock, which starts its build:
    # nothing is dispatched, as a dispatched run counts for no pull
    # request.
    assert git.run(origin, "show", f"{BRANCH}:upstream.lock") == "openwrt new"
    assert not [call for call in calls if call.startswith("workflow run")]
    assert calls[-1].startswith(f"pr create --base main --head {BRANCH} ")


@spec(
    CAPABILITY,
    "A bump pushed with a token that starts workflows",
    "No token that starts workflows",
)
def test_a_bump_without_its_token_pushes_nothing(tmp_path: Path) -> None:
    # The bot's push and its gh take the secret, in the one step that
    # pushes; the checkout, with the workflow's token, keeps no
    # credential for any other step (release-chain-hardening D3).
    steps = _bump_steps()
    (checkout,) = [
        step for step in steps if step.get("uses", "").startswith("actions/checkout@")
    ]
    assert checkout["with"] == {"persist-credentials": False}
    assert [step for step in steps if PUSH_CREDENTIAL in str(step)] == [
        step for step in steps if step.get("name") == "Open the pull request"
    ]
    (step,) = [step for step in steps if step.get("name") == "Open the pull request"]
    assert (
        step["env"]["PUSH_TOKEN"]
        == step["env"]["GH_TOKEN"]
        == f"${{{{ {PUSH_CREDENTIAL} }}}}"
    )
    origin, clone = _github(tmp_path)
    result, calls = _open_pull_request(tmp_path, clone, has_token=False)
    assert result.returncode != 0
    assert "BUMP_PUSH_TOKEN" in result.stderr
    assert not git.run(origin, "branch", "--list", BRANCH)
    assert not calls
    # Upstream did not move: nothing to push, and no token needed.
    unmoved = tmp_path / "unmoved"
    unmoved.mkdir()
    result, calls = _open_pull_request(unmoved, clone, has_token=False, moved=False)
    assert result.returncode == 0, result.stderr
    assert not calls


@spec(CAPABILITY, "A weekly PR when upstream has updates", "Bump run again")
@pytest.mark.parametrize(
    "pulls", ["", "7\n"], ids=["without its pull request", "with it"]
)
def test_a_bump_run_again_keeps_the_branch(tmp_path: Path, pulls: str) -> None:
    origin, clone = _github(tmp_path, branch_commits=2)
    before = git.run(origin, "rev-parse", BRANCH)
    result, calls = _open_pull_request(tmp_path, clone, pulls=pulls)
    assert result.returncode == 0, result.stderr
    assert git.run(origin, "rev-parse", BRANCH) == before
    assert not [call for call in calls if call.startswith("workflow run")]
    created = [call for call in calls if call.startswith("pr create")]
    assert len(created) == (0 if pulls else 1)


# The pins of a repository the pin audit reads (pin-audit D1): honk's
# tag, doona and einat by their versions, doona's pnpm.
PIN_FEED = frozendict(
    {
        "honk": (
            "HONK_TAG:=v0.1.0-beta.7\n"
            "PKG_SOURCE_URL:=https://codeload.github.com/daeuniverse/honk"
            "/tar.gz/refs/tags/$(HONK_TAG)?\n"
        ),
        "doona": (
            "PKG_VERSION:=0.1.0-rc.7\n"
            "PKG_SOURCE_URL:=https://codeload.github.com/Zakkaus/doona"
            "/tar.gz/refs/tags/v$(PKG_VERSION)?\n"
            "PNPM_VERSION:=11.15.1\n"
        ),
        "einat": (
            "PKG_VERSION:=0.2.0\n"
            "PKG_SOURCE_URL:=https://codeload.github.com/EHfive/einat-ebpf"
            "/tar.gz/refs/tags/v$(PKG_VERSION)?\n"
        ),
    }
)
# The report's columns.
PIN_COLUMNS = ("pin", "ours", "upstream", "state")
# What honk's pinned tag pins of doona, and doona's of pnpm.
HONK_PINS = "BPF_LINKER_VERSION=0.11.0\nDOONA_VERSION=0.1.0-rc.7\n"
DOONA_PACKAGE = '{"packageManager": "pnpm@11.15.1+sha512.0123"}\n'


def _tagged(github: Path, name: str, tags: dict[str, dict[str, str]]) -> None:
    """Make the GitHub stand-in of the repository ``name``.

    Each of ``tags`` names a commit of its own that holds the files it
    maps, by their paths.
    """
    repository = github / f"{name}.git"
    repository.mkdir(parents=True)
    git.run(repository, "init", "-q", "-b", "main")
    for tag, files in tags.items():
        for path, content in files.items():
            (repository / path).parent.mkdir(parents=True, exist_ok=True)
            (repository / path).write_text(content, encoding="utf-8")
        git.run(repository, "add", "-A")
        _commit(repository, tag)
        git.run(repository, "tag", tag)


def _pin_audit(
    tmp_path: Path,
    tags: dict[str, dict[str, dict[str, str]]],
    *args: str | Path,
    feed: Mapping[str, str] = PIN_FEED,
) -> str:
    """Run pin-audit.sh on a repository of ``feed``'s pins; its report.

    GitHub is a directory of stand-ins, one for each repository ``tags``
    names, with those tags, beside those already in ``tmp_path/github``.
    ``args`` follow ``--root``.
    """
    root = tmp_path / "root"
    for package, makefile in feed.items():
        (root / "feed" / "net" / package).mkdir(parents=True)
        (root / "feed" / "net" / package / "Makefile").write_text(
            makefile, encoding="utf-8"
        )
    (root / "upstream.lock").write_text(
        f"openwrt https://github.com/openwrt/openwrt.git {'0' * 40} 1 weekly\n",
        encoding="utf-8",
    )
    github = tmp_path / "github"
    for name, tagged in tags.items():
        _tagged(github, name, tagged)
    return process.run(
        REPO_DIR / "scripts" / "pin-audit.sh",
        "--root",
        root,
        *args,
        env={
            **os.environ,
            **git.IDENTITY,
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.{github.as_uri()}/.insteadOf",
            "GIT_CONFIG_VALUE_0": "https://github.com/",
        },
    )


def _rows(report: str) -> dict[str, list[str]]:
    """Key the report's rows by pin: the cells after the first."""
    rows = (line.strip("|").split(" | ") for line in report.splitlines())
    return {
        cells[0].strip(): [cell.strip() for cell in cells[1:]]
        for cells in rows
        if len(cells) == len(PIN_COLUMNS)
    }


@spec(CAPABILITY, "A weekly report of the other pins", "A pin behind upstream")
def test_a_pin_behind_upstream_is_reported(tmp_path: Path) -> None:
    report = _pin_audit(
        tmp_path,
        {
            # A release pin moves to releases alone; a pre-release to
            # either.
            "EHfive/einat-ebpf": {
                tag: {} for tag in ("v0.2.0", "v0.3.0-rc.1", "v0.2.1")
            },
            "daeuniverse/honk": {
                "v0.1.0-beta.7": {".github/ci/pins.env": HONK_PINS},
                "v0.1.0-beta.8": {},
            },
            "Zakkaus/doona": {"v0.1.0-rc.7": {"package.json": DOONA_PACKAGE}},
        },
    )
    rows = _rows(report)
    einat, state = rows["einat (EHfive/einat-ebpf)"][1:]
    assert einat == "`v0.2.1`"
    assert state.startswith("**behind**: tagged ")
    honk, state = rows["honk (daeuniverse/honk)"][1:]
    assert honk == "`v0.1.0-beta.8`"
    assert state.startswith("**behind**")
    assert rows["pnpm (doona)"] == [
        "`11.15.1`",
        "`11.15.1`",
        "current, as doona v0.1.0-rc.7's packageManager",
    ]


@spec(CAPABILITY, "A weekly report of the other pins", "A pin that follows honk's")
def test_a_pin_that_follows_honk_s_is_audited_against_it(tmp_path: Path) -> None:
    report = _pin_audit(
        tmp_path,
        {
            "daeuniverse/honk": {
                "v0.1.0-beta.7": {
                    ".github/ci/pins.env": HONK_PINS.replace("rc.7", "rc.6")
                }
            },
            # A newer doona is no reason to move: honk's pin is.
            "Zakkaus/doona": {
                "v0.1.0-rc.7": {"package.json": DOONA_PACKAGE},
                "v0.1.0-rc.8": {},
            },
        },
    )
    rows = _rows(report)
    assert rows["doona (Zakkaus/doona)"] == [
        "`0.1.0-rc.7`",
        "`0.1.0-rc.6`",
        "**differs** from honk v0.1.0-beta.7's DOONA_VERSION",
    ]
    # A repository that cannot be read fails nothing.
    assert rows["einat (EHfive/einat-ebpf)"][2].startswith("not read: ")


# sing-box-dashboard's pins: a commit of its main branch, the commit of
# its submodule, and pnpm.
DASHBOARD = "SagerNet/sing-box-dashboard"
THEMES = "mbadolato/iTerm2-Color-Schemes"
SUBMODULE = "vendor/iterm2-color-schemes"


def _dashboard(tmp_path: Path, *, themes_pin: str | None = None) -> dict[str, str]:
    """Make stand-ins of the dashboard and its submodule; return a feed.

    The dashboard pins the first of its two commits, which names
    the submodule's commit and pnpm 12.28.0; the feed pins
    ``themes_pin``, or that same commit.
    """
    themes = tmp_path / "github" / f"{THEMES}.git"
    themes.mkdir(parents=True)
    git.run(themes, "init", "-q", "-b", "main")
    submodule = _commit(themes, "themes")
    dashboard = tmp_path / "github" / f"{DASHBOARD}.git"
    dashboard.mkdir(parents=True)
    git.run(dashboard, "init", "-q", "-b", "main")
    (dashboard / "package.json").write_text(
        '{"packageManager": "pnpm@12.28.0"}\n', encoding="utf-8"
    )
    git.run(dashboard, "add", "package.json")
    gitlink = f"160000,{submodule},{SUBMODULE}"
    git.run(dashboard, "update-index", "--add", "--cacheinfo", gitlink)
    pinned = _commit(dashboard, "pinned")
    _commit(dashboard, "newer")
    makefile = (
        f"PKG_SOURCE_VERSION:={pinned}\n"
        f"PKG_SOURCE_URL:=https://codeload.github.com/{DASHBOARD}"
        "/tar.gz/$(PKG_SOURCE_VERSION)?\n"
        "PNPM_VERSION:=12.28.0\n"
        f"THEMES_VERSION:={themes_pin or submodule}\n"
        f"  URL:=https://codeload.github.com/{THEMES}/tar.gz/$(THEMES_VERSION)?\n"
    )
    return {**PIN_FEED, "sing-box-dashboard": makefile}


@spec(CAPABILITY, "A weekly report of the other pins", "A pin to a commit")
def test_a_pin_to_a_commit_is_audited_against_its_branch_s_head(tmp_path: Path) -> None:
    feed = _dashboard(tmp_path)
    rows = _rows(_pin_audit(tmp_path, {}, feed=feed))
    head = git.run(tmp_path / "github" / f"{DASHBOARD}.git", "rev-parse", "HEAD")
    ours, theirs, state = rows[f"sing-box-dashboard ({DASHBOARD})"]
    assert ours != theirs == f"`{head}`"
    assert state.startswith("**behind**: committed ")
    assert rows["pnpm (sing-box-dashboard)"][2].startswith("current, as ")


@spec(CAPABILITY, "A weekly report of the other pins", "A pin that follows a submodule")
def test_a_pin_that_follows_a_submodule_is_audited_against_it(tmp_path: Path) -> None:
    other = "0" * 40
    rows = _rows(_pin_audit(tmp_path, {}, feed=_dashboard(tmp_path, themes_pin=other)))
    submodule = git.run(tmp_path / "github" / f"{THEMES}.git", "rev-parse", "HEAD")
    ours, theirs, state = rows[f"sing-box-dashboard ({THEMES})"]
    assert (ours, theirs) == (f"`{other}`", f"`{submodule}`")
    assert state.startswith(f"**differs** from {SUBMODULE} at sing-box-dashboard's ")


@spec(
    CAPABILITY,
    "A weekly report of the other pins",
    "The report in the bump's pull request",
)
@pytest.mark.parametrize("moved", [True, False], ids=["upstream moved", "no bump"])
def test_the_report_goes_below_the_pull_request_s_text(
    tmp_path: Path, *, moved: bool
) -> None:
    steps = {step.get("name"): step for step in _bump_steps()}
    names = list(steps)
    assert (
        names.index("Bump upstream.lock")
        < names.index("Audit the other pins")
        < names.index("Open the pull request")
    )
    # The step as the runner runs it, with nix and just standing in:
    # just prints its arguments as the report.
    directory = tmp_path / "bin"
    directory.mkdir()
    stand_ins = {
        "nix": '#!/bin/sh\nwhile [ "$1" != -c ]; do shift; done\nshift\nexec "$@"\n',
        "just": '#!/bin/sh\necho "$@"\n',
    }
    for name, script in stand_ins.items():
        (directory / name).write_text(script, encoding="utf-8")
        (directory / name).chmod(0o755)
    runner = tmp_path / "runner"
    runner.mkdir()
    summary = runner / "summary.md"
    subprocess.run(
        ["bash", "-e", "-c", steps["Audit the other pins"]["run"]],
        check=True,
        env={
            **os.environ,
            "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}",
            "RUNNER_TEMP": str(runner),
            "GITHUB_STEP_SUMMARY": str(summary),
        },
    )
    text = runner / "pull-request.md"
    assert summary.read_text(encoding="utf-8") == f"pin-audit --into {text}\n"
    # The audit itself: the report below the text the bump wrote, and no
    # text of its own when the bump wrote none.
    written = "upstream: bump openwrt\n\nthe commits\n" if moved else ""
    text.write_text(written, encoding="utf-8")
    report = _pin_audit(tmp_path, {}, "--into", text)
    assert "## Pins outside upstream.lock" in report
    expected = f"{written}\n{report}" if moved else ""
    assert text.read_text(encoding="utf-8") == expected


def _build_jobs() -> JSONObject:
    return cast(
        "JSONObject",
        yaml.safe_load((WORKFLOWS / "build.yml").read_text(encoding="utf-8"))["jobs"],
    )


def _needs(job: JSONObject) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


@spec(
    CAPABILITY,
    "The drill's check from the bump branch's own run",
    "A commit pushed to a bump branch",
)
def test_a_push_to_a_bump_branch_runs_its_build() -> None:
    triggers = yaml.safe_load((WORKFLOWS / "build.yml").read_text(encoding="utf-8"))[
        True
    ]
    assert triggers["push"]["branches"] == ["main", "bump/**"]
    # The same commits run it as on a pull request.
    assert triggers["push"]["paths"] == triggers["pull_request"]["paths"]


@spec(
    CAPABILITY,
    "The drill's check from the bump branch's own run",
    "The PR's own run of a bump",
)
def test_a_bump_s_pull_request_run_builds_nothing_and_reports_no_drill_check() -> None:
    jobs = _build_jobs()
    # The host stage is skipped, and every job but the drill check needs
    # it, directly or through sign, which no pull request's run reaches.
    assert jobs["host-toolchain"]["if"] == f"${{{{ !({BUMP_PULL_REQUEST}) }}}}"
    assert "github.event_name != 'pull_request'" in jobs["sign"]["if"]

    def reaches(name: str, goal: str) -> bool:
        return name == goal or any(reaches(need, goal) for need in _needs(jobs[name]))

    for name, job in jobs.items():
        if name in {"host-toolchain", "upgrade-drill"}:
            continue
        assert reaches(name, "host-toolchain") or reaches(name, "sign"), name
        # always() or !cancelled() would run it whatever its needs did,
        # unless it then asks for the success of a job that needs the
        # host stage, or excludes pull requests.
        condition = str(job.get("if", ""))
        if "always()" in condition or "!cancelled()" in condition:
            assert any(
                f"needs.{need}.result == 'success'" in condition
                and reaches(need, "host-toolchain")
                for need in _needs(job)
            ) or ("github.event_name != 'pull_request'" in condition), name
    # The drill check runs in every run, under another name in this one,
    # so main's required check waits for the bump branch's own run. (A
    # ubsan run, which no pull request starts, names it before.)
    check = jobs["upgrade-drill"]
    assert check["if"] == "always()"
    assert check["name"].endswith(
        f" || {BUMP_PULL_REQUEST} && 'upgrade-drill of the branch'"
        " || 'upgrade-drill' }}"
    )
    (step,) = [step for step in check["steps"] if "run" in step]
    flag = "--bump-pull-request"
    assert step["env"]["RUN"] == (
        f"${{{{ {BUMP_PULL_REQUEST} && '{flag}'"
        " || github.event_name == 'pull_request' && '--pull-request' || '' }}"
    )
    assert "just drill-check $RUN " in step["run"]
    # The results such a run has: nothing built, tested or signed. In a
    # bump's pull request the check passes, naming the run that reports
    # it; in another pull request's run the same results fail it.
    for bump in (True, False):
        result = process.result(
            REPO_DIR / "scripts" / "drill-check.sh",
            flag if bump else "--pull-request",
            *("skipped", "skipped", "skipped"),
        )
        assert (result.returncode == 0) == bump, result.stderr
        assert ("its branch's push run reports" in result.stderr) == bump


@spec(CAPABILITY, "Every pull request drilled", "A pull request's drill")
def test_a_pull_request_drills_its_own_build_with_test_keys() -> None:
    jobs = _build_jobs()
    drill = jobs["drill"]
    # Beside the system tests, once the boards are built; on a push,
    # after signing.
    assert "firmware" in _needs(drill)
    assert "system-test" not in _needs(drill)
    condition = drill["if"]
    assert "github.event_name == 'pull_request' && needs.sign.result == 'skipped'" in (
        condition
    )
    assert "needs.sign.result == 'success'" in condition
    # The signed candidate only where signing ran; else the tests sign
    # the run's own build (candidate_output) with keys of their own.
    signed = [
        step
        for step in drill["steps"]
        if step.get("with", {}).get("name") == "firmware-signed"
    ]
    assert [step.get("if") for step in signed] == ["needs.sign.result == 'success'"]
    (run,) = [step for step in drill["steps"] if "-m drill" in step.get("run", "")]
    assert run["env"]["ORBYT_SIGNED"].startswith(
        "${{ needs.sign.result == 'success' && "
    )
    assert run["env"]["ORBYT_SIGNED"].endswith(" || '' }}")
    # The drill check requires it: a pull request's skipped drill fails.
    result = process.result(
        REPO_DIR / "scripts" / "drill-check.sh",
        *("--pull-request", "success", "skipped", "skipped"),
    )
    assert result.returncode != 0
    assert "every board's drill must pass" in result.stderr


def _preimage(patch: Path, root: Path) -> None:
    """Write under ``root`` the files ``patch`` changes, as it expects.

    A file holds the context and removed lines of its hunks, in order:
    enough for ``git apply`` to find every hunk.
    """
    for diff in re.split(r"(?m)^diff --git ", patch.read_text(encoding="utf-8"))[1:]:
        old = re.search(r"(?m)^--- a/(.+)$", diff)
        if old is None:
            continue  # a file the patch adds
        lines: list[str] = []
        hunk = False
        for line in diff.splitlines():
            hunk = hunk or line.startswith("@@")
            if hunk and line[:1] in ("", " ", "-"):
                lines.append(line[1:])
        target = root / old.group(1)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def _patch_step(
    tmp_path: Path, change: Callable[[Path], object]
) -> subprocess.CompletedProcess[str]:
    """Run the patch step on an openwrt commit that ``change`` made.

    ``change`` changes the openwrt repository's tree, which is then
    committed; a copy of this repository's scripts, with the BBRv3 patch
    alone in the openwrt series, pins that commit.
    """
    _upstreams(tmp_path, commits=1)
    openwrt = tmp_path / "openwrt"
    change(openwrt)
    git.run(openwrt, "add", ".")
    git.run(openwrt, "commit", "-q", "-m", "upstream's change")
    repository = tmp_path / "repository"
    shutil.copytree(REPO_DIR / "scripts", repository / "scripts")
    (repository / BBR_PATCH).parent.mkdir(parents=True)
    shutil.copy(REPO_DIR / BBR_PATCH, repository / BBR_PATCH)
    heads = {name: git.run(tmp_path / name, "rev-parse", "HEAD") for name in NAMES}
    _write_lock(tmp_path, repository / "upstream.lock", heads)
    # A tree as fetch leaves it: the pinned commit checked out.
    work = tmp_path / "work"
    tree = work / "openwrt"
    git.run(tmp_path, "clone", "-q", str(openwrt), str(tree))
    git.run(tree, "checkout", "-q", "--detach", heads["openwrt"])
    (tree / "feeds.conf").touch()
    return process.result(
        repository / "scripts" / "patch.sh",
        env={**os.environ, **git.IDENTITY, "ORBYT_WORKDIR": str(work)},
    )


@spec(CAPABILITY, "Fail clearly when patches do not apply", "BBRv3 patch conflict")
def test_a_patch_that_does_not_apply_is_named(tmp_path: Path) -> None:
    def own_bbr(openwrt: Path) -> None:
        # openwrt has a file of its own where our BBR patch adds one.
        _preimage(REPO_DIR / BBR_PATCH, openwrt)
        added = re.search(
            r"(?m)^--- /dev/null\n\+\+\+ b/(.+)$",
            (REPO_DIR / BBR_PATCH).read_text(encoding="utf-8"),
        )
        assert added is not None
        taken = openwrt / added.group(1)
        taken.parent.mkdir(parents=True, exist_ok=True)
        taken.write_text("upstream's own\n", encoding="utf-8")

    result = _patch_step(tmp_path, own_bbr)
    assert result.returncode != 0
    assert f"patch does not apply: {BBR_PATCH}" in result.stderr
    assert "upstream has its change" not in result.stderr


@spec(
    CAPABILITY,
    "Fail clearly when patches do not apply",
    "Upstream made a patch's change",
)
def test_a_patch_upstream_made_is_named_as_such(tmp_path: Path) -> None:
    def our_bbr(openwrt: Path) -> None:
        # openwrt took our BBR patch as it is.
        _preimage(REPO_DIR / BBR_PATCH, openwrt)
        git.run(openwrt, "apply", "--whitespace=nowarn", str(REPO_DIR / BBR_PATCH))

    result = _patch_step(tmp_path, our_bbr)
    assert result.returncode != 0
    assert (
        f"patch does not apply: {BBR_PATCH}: upstream has its change" in result.stderr
    )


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
    manifest = read_json(base / MANIFEST_FILE, Manifest)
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
        refusal = f"of {TAG} does not match {board.device}-manifest.json"
    assert result.returncode != 0
    assert refusal in result.stderr, result.stderr
    assert not (
        tmp_path / "work" / "out" / board.id / "drill-base" / MANIFEST_FILE
    ).exists()


@pytest.mark.drill
@spec(CAPABILITY, "A bump merged only after its upgrade drill", "Drill passes")
def test_the_drill_passes(drill: Drill) -> None:
    outcome = drill.run()
    assert outcome.confirmed, outcome
    assert outcome.slot != outcome.base_slot
    assert drill.is_configuration_kept(), json.dumps(drill.pushed)
    upgraded = drill.state()
    drill.install_fresh()
    assert drill.is_configuration_kept(), json.dumps(drill.pushed)
    assert differences(upgraded, drill.state(), ("upgraded", "fresh")) == []


@pytest.mark.drill
@spec(
    CAPABILITY,
    "A bump merged only after its upgrade drill",
    "Candidate fails the health check",
)
def test_a_failing_candidate_fails_the_drill(drill: Drill, online: Online) -> None:
    del online  # the router the drill runs on
    drill.register_failing_check()
    outcome = drill.run()
    assert not outcome.confirmed
    assert outcome.slot == outcome.base_slot  # rolled back
