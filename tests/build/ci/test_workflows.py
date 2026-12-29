"""build/ci: what every workflow of .github/ keeps to.

Runs cancel only what a newer commit superseded, only the jobs that
prepare their runner name the work volume, every action is pinned to a
commit, no checkout keeps a credential, and the weekly run builds and
tests the ubsan profile, keeping nothing.
"""

import json
import re
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.github import MAIN, Repository, run_script
from orbyt_tests.model.repository import TESTS_DIR
from orbyt_tests.model.workflows import (
    ACTIONS,
    DEPENDABOT,
    OWN_ACTION,
    WORKFLOWS,
    Workflow,
    action_steps,
    all_jobs,
    read,
)

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.model.data import JSONObject

CAPABILITY = "build/ci"
NIX = f"{OWN_ACTION}nix"
# A step's action, and what follows it on its line.
USES = re.compile(r"\buses:\s*(?P<action>\S+)(?P<comment>.*)$")
# An action pinned to a full 40-character commit SHA, with its release
# version comment.
PINNED = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}")
RELEASE_COMMENT = re.compile(r"\s+# v\d+(\.\d+)*")
# The work volume's variables, which runner-prepare.sh makes real.
WORK_VOLUME = ("ORBYT_WORKDIR", "ORBYT_TESTDIR")
# How a test names a document it reads: "docs", then each part of its
# path below.
DOCUMENT = re.compile(r'"docs"((?:\s*/\s*"[^"]+")+)')
# A weekly schedule: one day of the week.
WEEKLY = re.compile(r"^\d+ \d+ \* \* [0-6]$")
# The commands that build or test a profile, each of which names it, and
# how: as the workflow that called the job named it.
PROFILE_COMMANDS = re.compile(
    r"just (?:toolchain-key|toolchain-build|--no-deps build \S+|test \S+|"
    r"suite \S+|fetch patch config \S+) (\S+)"
)
PROFILE_VARIABLE = '"$ORBYT_PROFILE"'
# Reusable stage workflows shared by build.yml and ubsan.yml, and the
# required branch-protection status check.
STAGES = ("host", "firmware", "system-test")
REQUIRED_CHECK = "upgrade-drill"
# Pull requests share one concurrency group per ref so new pushes cancel
# older runs; branch runs each occupy their own group.
BUILD_GROUP = (
    "build-${{ github.event_name == 'pull_request' && github.ref || github.run_id }}"
)
# The number of the run of main that supersedes others.
RUN = 40


def _run(
    number: int,
    status: str,
    *,
    branch: str = "main",
    event: str = "push",
    publish: str | None = None,
) -> dict[str, object]:
    """Return a run of the build workflow as GitHub's API lists it.

    ``publish`` is its publish job's status, None before it has one.
    """
    jobs = [] if publish is None else [{"id": 1, "name": "publish", "status": publish}]
    return {
        "id": 1000 + number,
        "run_number": number,
        "status": status,
        "head_branch": branch,
        "event": event,
        "jobs": jobs,
    }


def _still_going(
    tmp_path: Path,
    *runs: dict[str, object],
    branches: tuple[str, ...] = ("main",),
) -> list[object]:
    """Start main's run RUN beside ``runs``; those that go on, by id."""
    result, _ = run_script(
        tmp_path,
        Repository(branches=list(branches), runs=list(runs)),
        "runs-cancel.sh",
        ref=MAIN,
        GITHUB_RUN_NUMBER=str(RUN),
    )
    assert result.returncode == 0, result.stderr
    left = json.loads((tmp_path / "bin" / "github.json").read_text(encoding="utf-8"))
    return [run["id"] for run in left["runs"] if run["status"] != "completed"]


@spec(
    CAPABILITY,
    "Workflows cancel only their own superseded runs",
    "Re-run of an older run",
)
def test_a_rerun_cancels_no_newer_run(tmp_path: Path) -> None:
    for name in ("build", "ubsan"):
        concurrency = Workflow.load(name).definition["concurrency"]
        assert concurrency["cancel-in-progress"] == "${{ github.run_attempt == '1' }}"
    # On a branch, a re-run has its run's number, and cancels by it.
    newer = _run(RUN + 1, "in_progress")
    assert _still_going(tmp_path, newer) == [newer["id"]]


@spec(
    CAPABILITY,
    "Workflows cancel only their own superseded runs",
    "A run that publishes",
)
def test_a_run_that_publishes_goes_on(tmp_path: Path) -> None:
    build = Workflow.load("build")
    # GitHub cancels a pull request's runs alone, whatever they do; a
    # branch's are the first job's to cancel.
    assert build.definition["concurrency"]["group"] == BUILD_GROUP
    supersede = build.jobs["supersede"]
    assert supersede.condition == "github.event_name != 'pull_request'"
    assert supersede.needs == []
    assert supersede.commands[-1].endswith(" just runs-cancel")
    live_bump = "bump/2026-12-15"
    deleted_bump = "bump/2026-12-14"
    publishes = _run(RUN - 1, "in_progress", publish="in_progress")
    others = [
        _run(RUN - 2, "waiting"),
        _run(RUN - 3, "in_progress"),
        # Every job done but the last, which waits for its runner.
        _run(RUN - 4, "in_progress", publish="queued"),
        # Waiting for signing approval after its bump/* branch merged
        # and was deleted.
        _run(RUN - 7, "waiting", branch=deleted_bump),
    ]
    elsewhere = [
        _run(RUN - 5, "in_progress", branch=deleted_bump),
        _run(RUN - 8, "waiting", branch=live_bump),
        _run(RUN - 9, "waiting", branch=deleted_bump, publish="in_progress"),
        _run(RUN - 6, "in_progress", event="pull_request"),
        _run(RUN, "in_progress"),
    ]
    assert _still_going(
        tmp_path, publishes, *others, *elsewhere, branches=("main", live_bump)
    ) == [run["id"] for run in (publishes, *elsewhere)]


@spec(
    CAPABILITY,
    "Workflows cancel only their own superseded runs",
    "Weekly audit and a push",
)
def test_no_workflow_cancels_another() -> None:
    # Each that starts by itself has a group of its own, by its name.
    for workflow in Workflow.load_all():
        if "workflow_call" in workflow.triggers:
            continue
        group = workflow.definition["concurrency"]["group"]
        assert group.split("-", 1)[0] == workflow.name
    assert "schedule" in Workflow.load("audit").triggers
    assert "schedule" not in Workflow.load("check").triggers


def _documents_tests_read() -> list[str]:
    return sorted(
        {
            "/".join(["docs", *re.findall(r'"([^"]+)"', parts)])
            for module in TESTS_DIR.rglob("*.py")
            for parts in DOCUMENT.findall(module.read_text(encoding="utf-8"))
        }
    )


@spec(CAPABILITY, "Documents that tests read run the tests", "A document a test reads")
@pytest.mark.parametrize("event", ["push", "pull_request"])
def test_a_document_a_test_reads_runs_the_build(event: str) -> None:
    documents = _documents_tests_read()
    assert documents
    paths = Workflow.load("build").triggers[event]["paths"]
    assert paths[paths.index("!**/*.md") + 1 :] == documents


@spec(CAPABILITY, "Documents that tests read run the tests", "A document no test reads")
@pytest.mark.parametrize("event", ["push", "pull_request"])
def test_other_documentation_does_not_run_the_build(event: str) -> None:
    paths = Workflow.load("build").triggers[event]["paths"]
    # GitHub reads the patterns in order, the last that matches
    # deciding: code runs the build, then documentation does not, then
    # the documents tests read do again.
    assert paths[: paths.index("!**/*.md") + 1] == [
        "**",
        "!openspec/**",
        "!docs/**",
        "!**/*.md",
    ]


@spec(CAPABILITY, "One pinned Nix in every job", "Installer of every job")
def test_every_job_installs_the_one_pinned_nix() -> None:
    (installer,) = [step for step in action_steps("nix") if "uses" in step]
    # Its commit names the release of Nix and the installer's SHA-256
    # (every action is pinned to a commit: below).
    assert installer["uses"].startswith("cachix/install-nix-action@")
    assert not {"install_url", "install_sha256"} & set(installer.get("with", {}))
    for name, job in all_jobs().items():
        uses = [step.get("uses", "") for step in job.own_steps]
        assert [use for use in uses if "nix" in use.lower() and use != NIX] == [], name
        runs_nix = any(
            re.search(r"\bnix\b", step.get("run", "")) for step in job.own_steps
        )
        assert runs_nix == (NIX in uses), name


def _dependabot(ecosystem: str) -> list[JSONObject]:
    """Return what Dependabot updates of one package ecosystem."""
    return [
        update
        for update in read(DEPENDABOT)["updates"]
        if update["package-ecosystem"] == ecosystem
    ]


@spec(CAPABILITY, "Every action pinned to a commit", "Actions the workflows use")
def test_every_action_is_pinned_to_a_commit() -> None:
    pinned = []
    for path in (*WORKFLOWS.glob("*.yml"), *ACTIONS.glob("*/action.yml")):
        for line in path.read_text(encoding="utf-8").splitlines():
            used = USES.search(line)
            if used is None or used["action"].startswith("./"):
                continue
            # A full commit, and the release it is, for the reader and
            # for Dependabot.
            assert PINNED.fullmatch(used["action"]), f"{path.name}: {line.strip()}"
            assert RELEASE_COMMENT.fullmatch(used["comment"]), f"{path.name}: {line}"
            pinned.append(path)
    assert pinned
    # Dependabot proposes newer commits for the workflows' actions and
    # for those of the repository's own actions alike.
    (actions,) = _dependabot("github-actions")
    assert set(actions["directories"]) == {"/", "/.github/actions/*"}
    assert actions["cooldown"]["default-days"] >= 7


@spec(CAPABILITY, "The locks proposed weekly", "Dependabot's updates of the locks")
def test_the_locks_are_proposed_weekly() -> None:
    # The flake's inputs, the tests' packages and the daemons' crates
    # move as the actions do: once a week, in one pull request each,
    # what has been out a week.
    for ecosystem, directory in (("nix", "/"), ("uv", "/tests"), ("cargo", "/crates")):
        (update,) = _dependabot(ecosystem)
        assert update["directory"] == directory, ecosystem
        assert update["schedule"]["interval"] == "weekly", ecosystem
        assert update["cooldown"]["default-days"] >= 7, ecosystem
        (group,) = update["groups"].values()
        assert group["patterns"] == ["*"], ecosystem


@spec(CAPABILITY, "No credential left in a checkout", "Checkouts of the workflows")
def test_no_checkout_keeps_a_credential() -> None:
    checkouts = [
        (name, step)
        for name, job in all_jobs().items()
        for step in job.using("actions/checkout")
    ]
    assert checkouts
    for name, step in checkouts:
        assert step["with"]["persist-credentials"] is False, name
        assert "token" not in step["with"], name


@spec(
    CAPABILITY,
    "The work volume only where a job makes it",
    "A job that does not prepare its runner",
)
def test_only_a_job_that_prepares_its_runner_names_the_work_volume() -> None:
    # Jobs that skip runner preparation lack a mounted work volume, so
    # ORBYT_WORKDIR and ORBYT_TESTDIR belong strictly to prepared jobs.
    for workflow in Workflow.load_all():
        assert not set(workflow.definition.get("env", {})) & set(WORK_VOLUME)
    prepared = []
    for name, job in all_jobs().items():
        names = any(variable in job.text for variable in WORK_VOLUME)
        assert names == job.prepares_runner, name
        if names:
            assert "ORBYT_WORKDIR" in job.definition["env"], name
            prepared.append(name)
    assert prepared == [
        "firmware/firmware",
        "host/toolchain",
        "system-test/system-test",
    ]


@spec(CAPABILITY, "A weekly build under UBSan", "The weekly run")
def test_the_weekly_run_builds_and_tests_the_ubsan_profile() -> None:
    build, ubsan = Workflow.load("build"), Workflow.load("ubsan")
    (schedule,) = ubsan.triggers["schedule"]
    assert WEEKLY.match(schedule["cron"]), schedule
    # The stages of the build workflow, with that profile: every board
    # and every suite, as for ci.
    for name in STAGES:
        stage, own = ubsan.jobs[name].definition, build.jobs[name].definition
        assert stage["uses"] == own["uses"] == f"./.github/workflows/{name}.yml"
        assert own["with"]["profile"] == "ci"
        given = own["with"] | {"profile": "ubsan"}
        if name == "system-test":
            given["reversed"] = True
        assert stage["with"] == given, name
    # Every step of theirs that builds or tests a profile names the
    # run's, and so does what one hands to the next.
    named = {
        (stage, found)
        for stage in STAGES
        for job in Workflow.load(stage).jobs.values()
        for command in job.commands
        for found in PROFILE_COMMANDS.findall(command)
    }
    assert named == {(stage, PROFILE_VARIABLE) for stage in STAGES}
    firmware = Workflow.load("firmware").jobs["firmware"]
    tests = Workflow.load("system-test").jobs["system-test"]
    handed = firmware.step("Unsigned firmware")["with"]["path"]
    assert handed.endswith("/${{ inputs.profile }}")
    assert tests.step("Firmware")["with"]["path"] == handed


@spec(CAPABILITY, "A weekly build under UBSan", "Nothing kept from a ubsan run")
def test_a_ubsan_run_keeps_nothing() -> None:
    # It goes no further than the stages: it prunes, signs and
    # publishes nothing.
    assert tuple(Workflow.load("ubsan").jobs) == STAGES
    firmware = Workflow.load("firmware").jobs["firmware"]
    for name in ("Save build caches", "Image audit"):
        assert firmware.step(name)["if"].endswith("inputs.profile == 'ci'"), name


@spec(CAPABILITY, "A weekly build under UBSan", "The weekly run and a push to main")
def test_the_weekly_run_and_a_push_run_apart() -> None:
    build, ubsan = Workflow.load("build"), Workflow.load("ubsan")
    assert "schedule" not in build.triggers
    assert "push" not in ubsan.triggers
    groups = {
        workflow.definition["concurrency"]["group"] for workflow in (build, ubsan)
    }
    assert len(groups) == 2


@spec(
    CAPABILITY,
    "A weekly build under UBSan",
    "A ubsan run on a pull request's branch",
)
def test_a_ubsan_run_reports_no_required_check() -> None:
    build, ubsan = Workflow.load("build"), Workflow.load("ubsan")
    assert "workflow_dispatch" in ubsan.triggers
    assert REQUIRED_CHECK in build.jobs
    for name, job in ubsan.run_jobs.items():
        assert REQUIRED_CHECK not in (name, job.definition.get("name")), name


@spec(
    CAPABILITY,
    "The workflows' variables named for the project",
    "The run's profile in a variable of its own",
)
def test_the_run_s_variables_are_the_project_s() -> None:
    # What a workflow or a job gives all its steps reaches OpenWrt's
    # make too, which takes some of its variables from the environment:
    # a PROFILE of ci chose a device profile of that name, and no image.
    given = {
        variable
        for workflow in Workflow.load_all()
        for part in (workflow.definition, *workflow.definition["jobs"].values())
        for variable in part.get("env", {})
    }
    assert "ORBYT_PROFILE" in given
    assert {name for name in given if not name.startswith("ORBYT_")} == set()
