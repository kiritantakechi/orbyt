"""release/upstream-bump: the weekly bump's lock, and its pull request.

The bump moves upstream.lock to the heads of upstreams the test makes,
and opens the pull request of its branch against a stand-in gh.
"""

import os
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import git, process, upstreams
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.workflows import Workflow

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

CAPABILITY = "release/upstream-bump"
# The step that pushes the branch and opens its pull request.
OPENING = "Open the pull request"
# The day a bump runs on, and so its branch.
DAY = "2026-10-26"
BRANCH = f"bump/{DAY}"
# The secret the bot pushes and opens the pull request with
# (bump-branch-runs D2).
PUSH_CREDENTIAL = "secrets.BUMP_PUSH_TOKEN"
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


def _bump(lock: Path, description: Path) -> subprocess.CompletedProcess[str]:
    return process.result(
        REPO_DIR / "scripts" / "upstream-bump.sh", description, "--lock", lock
    )


def _entry(lock: Path, name: str) -> list[str]:
    """Return the lock's entry of ``name``, its columns."""
    return next(
        columns
        for columns in map(str.split, lock.read_text(encoding="utf-8").splitlines())
        if columns[:1] == [name]
    )


@spec(CAPABILITY, "A weekly PR that moves the lock", "Upstream has updates")
def test_updates_make_a_pull_request(tmp_path: Path) -> None:
    lock, first = upstreams.make(tmp_path, commits=3)
    description = tmp_path / "pull-request.md"
    assert _bump(lock, description).returncode == 0
    title, _, *body = description.read_text(encoding="utf-8").splitlines()
    assert title.startswith(f"upstream: bump {' '.join(upstreams.NAMES)} (")
    text = "\n".join(body)
    for name in upstreams.NAMES:
        head = git.run(tmp_path / name, "rev-parse", "HEAD")
        assert f"| {name} | `{first[name]}` | `{head}` |" in text
        assert f"{head[:7]} {name} 3" in text
        assert _entry(lock, name)[2:] == [
            head,
            git.run(tmp_path / name, "log", "-1", "--format=%ct"),
        ]


@spec(CAPABILITY, "A weekly PR that moves the lock", "Upstream has no updates")
def test_no_updates_make_nothing(tmp_path: Path) -> None:
    lock, _ = upstreams.make(tmp_path, commits=1)
    before = lock.read_text(encoding="utf-8")
    description = tmp_path / "pull-request.md"
    result = _bump(lock, description)
    assert result.returncode == 0
    assert "has not moved" in result.stderr
    assert not description.exists()
    assert lock.read_text(encoding="utf-8") == before


@spec(CAPABILITY, "A weekly PR that moves the lock", "A source that cannot be read")
def test_a_source_that_cannot_be_read_moves_nothing(tmp_path: Path) -> None:
    lock, _ = upstreams.make(tmp_path, commits=2)
    before = lock.read_text(encoding="utf-8")
    last = tmp_path / upstreams.NAMES[-1]
    last.rename(tmp_path / "gone")
    description = tmp_path / "pull-request.md"
    result = _bump(lock, description)
    assert result.returncode != 0
    assert f"cannot read the head of {last}" in result.stderr
    assert lock.read_text(encoding="utf-8") == before
    assert not description.exists()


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
            upstreams.commit(clone, f"maintainer {number}")
        git.run(clone, "push", "-q", "origin", BRANCH)
        git.run(clone, "switch", "-q", "main")
        git.run(clone, "branch", "-q", "-D", BRANCH)
    (clone / "upstream.lock").write_text("openwrt new\n", encoding="utf-8")
    return origin, clone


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
    step = Workflow.load("bump").jobs["bump"].step(OPENING)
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
    job = Workflow.load("bump").jobs["bump"]
    (checkout,) = job.using("actions/checkout")
    assert checkout["with"] == {"persist-credentials": False}
    step = job.step(OPENING)
    assert [other for other in job.own_steps if PUSH_CREDENTIAL in str(other)] == [step]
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


@spec(CAPABILITY, "A weekly PR that moves the lock", "Bump run again")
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
