"""release/upstream-bump: which run drills, and reports that it did.

build.yml reports upgrade-drill, the check main's rules require, for
every pull request, from the results of the jobs that test and drill the
run's builds; a bump's is its branch's own run's.
"""

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.suites import load_suites
from orbyt_tests.model.workflows import Workflow

CAPABILITY = "release/upstream-bump"
DRILL_CHECK = REPO_DIR / "scripts" / "drill-check.sh"
BUMP = "--bump-pull-request"
# The condition that tells a bump pull request's run in build.yml, the
# same in every place that tests it (bump-branch-runs D3).
BUMP_PULL_REQUEST = (
    "github.event_name == 'pull_request' && startsWith(github.head_ref, 'bump/')"
)


@spec(
    CAPABILITY,
    "The drill's check from the bump branch's own run",
    "A commit pushed to a bump branch",
)
def test_a_push_to_a_bump_branch_runs_its_build() -> None:
    triggers = Workflow.load("build").triggers
    assert triggers["push"]["branches"] == ["main", "bump/**"]
    # The same commits run it as on a pull request.
    assert triggers["push"]["paths"] == triggers["pull_request"]["paths"]


@spec(
    CAPABILITY,
    "The drill's check from the bump branch's own run",
    "The PR's own run of a bump",
)
def test_a_bump_s_pull_request_run_builds_nothing_and_reports_no_drill_check() -> None:
    jobs = Workflow.load("build").jobs
    # The host stage is skipped, and every job but the drill check needs
    # it, directly or through sign, which no pull request's run reaches;
    # the job that ends a branch's older runs is for no pull request.
    assert jobs["host"].condition == f"${{{{ !({BUMP_PULL_REQUEST}) }}}}"
    assert "github.event_name != 'pull_request'" in jobs["sign"].condition

    def reaches(name: str, goal: str) -> bool:
        return name == goal or any(reaches(need, goal) for need in jobs[name].needs)

    for name, job in jobs.items():
        if name in {"host", "upgrade-drill"}:
            continue
        if job.condition == "github.event_name != 'pull_request'":
            continue
        assert reaches(name, "host"), name
        # always() or !cancelled() would run it whatever its needs did,
        # unless it excludes pull requests.
        if "always()" in job.condition or "!cancelled()" in job.condition:
            assert "github.event_name != 'pull_request'" in job.condition, name
    # The drill check runs in every run, under another name in this one,
    # so main's required check waits for the bump branch's own run.
    check = jobs["upgrade-drill"]
    assert check.condition == "always()"
    assert check.definition["name"] == (
        f"${{{{ {BUMP_PULL_REQUEST} && 'upgrade-drill of the branch'"
        " || 'upgrade-drill' }}"
    )
    step = check.step("Every board's drill")
    assert step["env"]["RUN"] == f"${{{{ {BUMP_PULL_REQUEST} && '{BUMP}' || '' }}}}"
    assert 'just drill-check ${RUN:+"$RUN"} ' in step["run"]
    # The results such a run has: nothing built, tested or signed. In a
    # bump's pull request the check passes, naming the run that reports
    # it; in another run the same results fail it.
    for flags in ((BUMP,), ()):
        result = process.result(DRILL_CHECK, *flags, *(["skipped"] * 3))
        assert (result.returncode == 0) == bool(flags), result.stderr
        assert ("its branch's push run reports" in result.stderr) == bool(flags)


@spec(CAPABILITY, "Every pull request drilled", "A pull request's drill")
def test_a_pull_request_drills_its_own_build_with_test_keys() -> None:
    build = Workflow.load("build").jobs
    # Every run's system tests include the drill of its own builds,
    # which the tests sign with keys of their own: the sign job's builds
    # are given to the drill after it alone.
    assert "drill" in {suite.name for suite in load_suites()}
    suites = "${{ needs.host.outputs.suites }}"
    assert build["system-test"].definition["with"]["suites"] == suites
    assert "signed" not in build["system-test"].definition["with"]
    assert build["system-test"].condition == ""
    drill = build["drill"]
    assert drill.definition["uses"] == build["system-test"].definition["uses"]
    assert drill.definition["with"]["suites"] == '["drill"]'
    assert drill.definition["with"]["signed"] is True
    assert drill.needs == ["host", "sign"]
    tests = Workflow.load("system-test").jobs["system-test"]
    assert tests.step("Signed firmware")["if"] == "inputs.signed"
    given = tests.step("System tests")["env"]["ORBYT_SIGNED"]
    assert given.startswith("${{ inputs.signed && ")
    assert given.endswith(" || '' }}")
