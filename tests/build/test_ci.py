"""build/ci: a build hands on its image and kmods with a manifest.

And the workflows: main's runs delete the caches of merged branches and
closed pull requests, branch runs save caches only within the quota's
room, main's toolchains stay in the registry, attested, the system test
jobs run every test module once, runs cancel only what a newer commit
superseded, only the jobs that prepare their runner name the work
volume, every action is pinned to a commit, and no checkout keeps a
credential. The cache and registry scripts run against a stand-in gh
and oras (orbyt_tests.model.github); the rest reads .github/.
"""

import hashlib
import itertools
import os
import re
from collections import Counter
from typing import TYPE_CHECKING, cast

import pytest
import yaml

from orbyt_tests import spec
from orbyt_tests.model import git, process
from orbyt_tests.model.boards import load
from orbyt_tests.model.fake_oras import artifact
from orbyt_tests.model.github import HEAD, MAIN, REPOSITORY, Repository, run_script
from orbyt_tests.model.outputs import MANIFEST_FILE, sha256
from orbyt_tests.model.repository import REPO_DIR, TESTS_DIR
from orbyt_tests.model.shell import library

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.model.outputs import Manifest

CAPABILITY = "build/ci"
# The proxy's backends, and the proxy's tests, which run against each
# (sing-box-default D3): whole modules, and the tests of what the
# services and the data disk have to do with the proxy.
SING_BOX = "sing-box"
HONK = "honk"
PROXY_TESTS = (
    "network/test_dns.py",
    "network/test_proxy_engine.py",
    "network/test_tc_hook_order.py",
    "network/test_transparent_proxy.py",
    "services/test_containers.py::test_container_reaches_a_proxied_target",
    "services/test_containers.py::test_the_proxy_restarts_beside_the_pods",
    "services/test_file_sharing.py::test_the_router_is_announced_beside_the_proxy",
    "services/test_traffic_accounting.py::test_a_download_through_honk_is_no_one_s",
    "services/test_vpn.py::test_tailnet_is_split_by_the_proxy",
    "services/test_vpn.py::test_wireguard_is_split_by_the_proxy",
    "storage/test_data_disk.py::test_a_proxy_stopped_as_the_disk_goes_stays_stopped",
    "storage/test_data_disk.py::test_the_proxy_keeps_its_state_in_ram_without_the_data_disk",
    "storage/test_data_disk.py::test_the_proxy_s_state_follows_the_data_disk",
)
WORKFLOWS = REPO_DIR / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "build.yml"
ACTIONS = REPO_DIR / ".github" / "actions"
NIX = ACTIONS / "nix" / "action.yml"
DEPENDABOT = REPO_DIR / ".github" / "dependabot.yml"
# A step's action, and what follows it on its line.
USES = re.compile(r"\buses:\s*(?P<action>\S+)(?P<comment>.*)$")
# An action at a full commit (release-chain-hardening D1), and the
# comment that names its release.
PINNED = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}")
RELEASE_COMMENT = re.compile(r"\s+# v\d+(\.\d+)*")
IMAGES = ("targets/*-factory.img.gz", "targets/*-sysupgrade.tar.gz")
KMODS = "targets/packages/packages.adb"
MIB = 1024 * 1024
# The work volume's variables, which runner-prepare.sh makes real.
WORK_VOLUME = ("ORBYT_WORKDIR", "ORBYT_TESTDIR")
# How a test names a document it reads: the path "docs", then its name.
DOCUMENT = re.compile(r'"docs"\s*/\s*"([^"]+)"')
# The run's profile, as the workflow and its jobs read it, and a weekly
# schedule: one day of the week (weekly-ubsan D1).
PROFILE_VARIABLE = '"$ORBYT_PROFILE"'
CI_ONLY = ("env.ORBYT_PROFILE == 'ci'", "needs.host-toolchain.outputs.profile == 'ci'")
WEEKLY = re.compile(r"^\d+ \d+ \* \* [0-6]$")
# The commands that build or test a profile, each of which names it.
PROFILE_COMMANDS = re.compile(
    r"just (?:toolchain-key|toolchain-build|--no-deps build \S+|test \S+|"
    r"fetch patch config \S+) (\S+)"
)


def _workflow(path: Path = WORKFLOW) -> JSONObject:
    return cast("JSONObject", yaml.safe_load(path.read_text(encoding="utf-8")))


def _triggers(path: Path = WORKFLOW) -> JSONObject:
    """Return a workflow's events, its key ``on``.

    YAML 1.1 reads the key as true.
    """
    return cast("JSONObject", yaml.safe_load(path.read_text(encoding="utf-8"))[True])


def _step(job: JSONObject, name: str) -> JSONObject:
    return next(step for step in job["steps"] if step.get("name") == name)


def _runs(job: JSONObject) -> list[str]:
    """Return the commands a job runs, in order.

    A step that uses one of the repository's own actions runs that
    action's commands in its place.
    """
    runs: list[str] = []
    for step in job.get("steps", []):
        action = step.get("uses", "")
        if action.startswith("./.github/actions/"):
            steps = _workflow(REPO_DIR / action / "action.yml")["runs"]["steps"]
            runs += [inner.get("run", "") for inner in steps]
        else:
            runs.append(step.get("run", ""))
    return runs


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


# A commit a branch moved to after its pull request merged.
MOVED_ON = "c" * 40


@spec(CAPABILITY, "Caches of ended branches deleted", "A merged branch")
def test_main_deletes_merged_branches_caches(tmp_path: Path) -> None:
    compare = {
        "merged": "behind",
        "identical": "identical",
        # Merged by rebase or squash: new commits on main, so the branch
        # is diverged from it, and its head is its pull request's.
        "rebased": "diverged",
        # Its pull request merged by rebase, then a commit more: a
        # branch still in use.
        "moved-on": "diverged",
        "ahead": "ahead",
        "diverged": "diverged",
    }
    repository = Repository(
        branches=["main", *compare],
        compare=compare,
        pulls={"1": "open"},
        heads={"moved-on": MOVED_ON},
        merged={"rebased": [HEAD], "moved-on": [HEAD]},
    )
    for branch in (*compare, "deleted"):
        repository.cache(f"refs/heads/{branch}", f"dl-{branch}")
    repository.cache("refs/pull/1/merge", "dl-pull")
    repository.cache(MAIN, "toolchain-1")
    # The caches job of main's run (scripts/cache-prune.sh).
    result, left = run_script(
        tmp_path, repository, "cache-prune.sh", "toolchain-1", ref=MAIN
    )
    assert result.returncode == 0, result.stderr
    # A branch merged into main, however it was merged, or one deleted,
    # keeps no cache; the others stay.
    assert sorted(ref for ref, _ in left) == [
        "refs/heads/ahead",
        "refs/heads/diverged",
        MAIN,
        "refs/heads/moved-on",
        "refs/pull/1/merge",
    ]


@spec(CAPABILITY, "Caches of ended branches deleted", "A closed pull request")
def test_main_deletes_closed_pull_requests_caches(tmp_path: Path) -> None:
    repository = Repository(pulls={"1": "closed", "2": "open"})
    for number in repository.pulls:
        repository.cache(f"refs/pull/{number}/merge", f"dl-{number}")
    repository.cache(MAIN, "toolchain-1")
    result, left = run_script(
        tmp_path, repository, "cache-prune.sh", "toolchain-1", ref=MAIN
    )
    assert result.returncode == 0, result.stderr
    assert sorted(ref for ref, _ in left) == [MAIN, "refs/pull/2/merge"]


@spec(CAPABILITY, "A compiler cache for each stage", "Stage names with a hyphen")
def test_a_stage_named_with_a_hyphen_keeps_its_newest_cache(tmp_path: Path) -> None:
    repository = Repository()
    repository.cache(MAIN, "toolchain-1")
    for run in ("1", "2"):
        for stage in ("r6s", "r6s-plus"):
            repository.cache(MAIN, f"compiler-cache-{stage}-settings-{run}")
    result, left = run_script(
        tmp_path, repository, "cache-prune.sh", "toolchain-1", ref=MAIN
    )
    assert result.returncode == 0, result.stderr
    assert sorted(key for _, key in left) == [
        "compiler-cache-r6s-plus-settings-2",
        "compiler-cache-r6s-settings-2",
        "toolchain-1",
    ]


# A commit its ref moved to after the run's (HEAD).
NEWER = "b" * 40


def _caches_of_a_rerun(repository: Repository, ref: str) -> None:
    """Add the caches of a ref's newer run, then a re-run's.

    The re-run of the older run saved its caches after the newer run.
    """
    for run in ("2", "1"):
        repository.cache(ref, f"toolchain-{run}")
        repository.cache(ref, f"dl-{run}")
        for stage in ("host", "r4s"):
            repository.cache(ref, f"compiler-cache-{stage}-settings-{run}")


@spec(
    CAPABILITY, "Caches deleted by a current run alone", "A re-run of a superseded run"
)
@pytest.mark.parametrize("ref", ["refs/heads/feature", MAIN])
def test_a_superseded_run_prunes_nothing(tmp_path: Path, ref: str) -> None:
    branch = ref.removeprefix("refs/heads/")
    repository = Repository(
        branches=["main", "feature"],
        compare={"feature": "ahead"},
        heads={branch: NEWER},
    )
    repository.compared(
        HEAD,
        NEWER,
        "ahead",
        [{"filename": "docs/ci.md"}, {"filename": "scripts/build.sh"}],
    )
    _caches_of_a_rerun(repository, ref)
    # On main, a deleted branch's caches too, which the newer run
    # deletes.
    repository.cache("refs/heads/deleted", "dl-deleted")
    result, left = run_script(
        tmp_path, repository, "cache-prune.sh", "toolchain-1", ref=ref
    )
    assert result.returncode == 0, result.stderr
    assert f"the newer run of {branch} prunes" in result.stderr
    assert len(left) == len(repository.caches)


@spec(
    CAPABILITY,
    "Main's caches kept while branches run",
    "Room for the jobs that save at once",
)
@pytest.mark.parametrize(("savers", "save"), [("1", "true"), ("2", "false")])
def test_room_counts_every_job_that_saves(
    tmp_path: Path, savers: str, save: str
) -> None:
    # Each board's job asks for its caches together, counted for every
    # board's.
    firmware = _workflow()["jobs"]["firmware"]
    room = _step(firmware, "Room for the caches")
    assert room["env"]["ORBYT_CACHE_SAVERS"] == "${{ strategy.job-total }}"
    assert '"$ORBYT_WORKDIR/dl" "$ORBYT_WORKDIR/compiler-cache"' in room["run"]
    for name in ("Save download cache", "Save compiler cache"):
        assert "steps.room.outputs.save == 'true'" in _step(firmware, name)["if"]
    # Room for one board's cache, not for two.
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "entry").write_bytes(os.urandom(MIB))
    repository = Repository()
    repository.cache(MAIN, "dl-main", 5 * MIB // 2)
    result, _ = run_script(
        tmp_path,
        repository,
        "cache-room.sh",
        str(cache),
        ref="refs/heads/feature",
        ORBYT_CACHE_QUOTA=str(4 * MIB),
        ORBYT_CACHE_SAVERS=savers,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"save={save}\n"


@spec(
    CAPABILITY,
    "Main's caches kept while branches run",
    "A job that fails before its downloads end",
)
def test_a_download_cache_follows_every_download() -> None:
    firmware = _workflow()["jobs"]["firmware"]
    steps = firmware["steps"]
    download = next(step for step in steps if step.get("id") == "download")
    assert download["run"] == "nix develop .#build -c just download"
    # The downloads end before the build starts, and the cache is saved
    # only when they all succeeded, whatever the build did.
    assert steps.index(download) < steps.index(_step(firmware, "Build firmware"))
    save = _step(firmware, "Save download cache")
    assert save["if"].startswith("always() && steps.download.outcome == 'success' && ")


# A toolchain's key, as scripts/toolchain-key.sh prints it.
TOOLCHAIN_KEY = "toolchain-" + "0" * 64
# Where the registry keeps it.
TOOLCHAIN_REFERENCE = f"ghcr.io/{REPOSITORY}/toolchain:{TOOLCHAIN_KEY}"
# The archive's name in the registry's artifact.
TOOLCHAIN_ARCHIVE = "toolchain-cache.tar.zst"
# The steps of the host stage that build the toolchain, and the
# condition each runs on.
BUILDS_THE_TOOLCHAIN = (
    "steps.cache.outputs.cache-hit != 'true' && steps.registry.outputs.hit != 'true'"
)


def _published(tmp_path: Path, repository: Repository) -> tuple[Path, bytes]:
    """Publish an archive as main's run does.

    Return the registry and the archive. Whether main's run attested it
    is ``repository``'s to say.
    """
    archive = tmp_path / "built.tar.zst"
    archive.write_bytes(os.urandom(MIB))
    registry = tmp_path / "registry"
    workdir = tmp_path / "main"
    workdir.mkdir()
    result, _ = run_script(
        workdir,
        repository,
        "toolchain-push.sh",
        TOOLCHAIN_KEY,
        str(archive),
        ref=MAIN,
        registry=registry,
        GITHUB_REPOSITORY=REPOSITORY,
        GH_TOKEN="token",
        GITHUB_ACTOR="maintainer",
    )
    assert result.returncode == 0, result.stderr
    return registry, archive.read_bytes()


def _pulled(
    tmp_path: Path, repository: Repository, registry: Path
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Run a branch's toolchain-pull.

    Return its result and the archive.
    """
    workdir = tmp_path / "branch"
    workdir.mkdir()
    archive = workdir / TOOLCHAIN_ARCHIVE
    result, _ = run_script(
        workdir,
        repository,
        "toolchain-pull.sh",
        TOOLCHAIN_KEY,
        str(archive),
        ref="refs/heads/feature",
        registry=registry,
        GITHUB_REPOSITORY=REPOSITORY,
        GH_TOKEN="token",
    )
    assert result.returncode == 0, result.stderr
    return result, archive


@spec(
    CAPABILITY,
    "A lost toolchain taken from the registry",
    "The cache lost main's toolchain",
)
def test_a_run_takes_main_s_toolchain_from_the_registry(tmp_path: Path) -> None:
    repository = Repository()
    registry, published = _published(tmp_path, repository)
    repository.attested.append(hashlib.sha256(published).hexdigest())
    result, archive = _pulled(tmp_path, repository, registry)
    assert result.stdout == "hit=true\n"
    assert archive.read_bytes() == published
    # The host stage then builds none of it, and saves it for the run's
    # firmware jobs.
    host = _workflow()["jobs"]["host-toolchain"]
    pull = _step(host, "Toolchain from the registry")
    assert pull["if"] == "steps.cache.outputs.cache-hit != 'true'"
    assert "just toolchain-pull" in pull["run"]
    for name in (
        "Compiler cache key",
        "Restore compiler cache",
        "Build tools and toolchains",
    ):
        assert _step(host, name)["if"] == BUILDS_THE_TOOLCHAIN, name
    assert (
        _step(host, "Save toolchain")["if"] == "steps.cache.outputs.cache-hit != 'true'"
    )


@spec(
    CAPABILITY,
    "A lost toolchain taken from the registry",
    "An archive without main's attestation",
)
def test_an_archive_main_did_not_attest_is_left(tmp_path: Path) -> None:
    # Under the key, but not attested by main's run of the build
    # workflow.
    registry, _ = _published(tmp_path, Repository())
    result, archive = _pulled(tmp_path, Repository(), registry)
    assert result.stdout == "hit=false\n"
    assert not archive.exists()
    assert "::warning::" in result.stderr


@spec(
    CAPABILITY, "A lost toolchain taken from the registry", "A key the registry lacks"
)
def test_a_toolchain_the_registry_lacks_is_built(tmp_path: Path) -> None:
    result, archive = _pulled(tmp_path, Repository(), tmp_path / "registry")
    assert result.stdout == "hit=false\n"
    assert not archive.exists()


@spec(CAPABILITY, "Main's toolchains kept in the registry", "Who publishes")
def test_main_s_run_alone_publishes_a_toolchain_it_attested(tmp_path: Path) -> None:
    jobs = _workflow()["jobs"]
    writers = sorted(
        name
        for name, job in jobs.items()
        if job.get("permissions", {}).get("packages") == "write"
    )
    assert writers == ["toolchain-publish"]
    publisher = jobs["toolchain-publish"]
    assert publisher["if"].startswith(
        "github.event_name == 'push' && github.ref == 'refs/heads/main' && "
    )
    assert publisher["needs"] == "host-toolchain"
    # It builds nothing: no prepared runner, and one recipe, the push.
    recipes = [run for run in _runs(publisher) if "just " in run]
    assert len(recipes) == 1
    assert "just toolchain-push" in recipes[0]
    assert all(
        step.get("with", {}).get("prepare-runner") is not True
        for step in publisher["steps"]
    )
    # The archive it publishes is the one it attested first.
    steps = publisher["steps"]
    attest = next(
        step for step in steps if step.get("uses", "").startswith("actions/attest@")
    )
    publish = _step(publisher, "Publish")
    assert steps.index(attest) < steps.index(publish)
    archive = attest["with"]["subject-path"]
    assert archive.replace("${{ runner.temp }}", "$RUNNER_TEMP") in publish["run"]
    # The host stage hands it over on main alone, when the registry
    # lacks it.
    host = jobs["host-toolchain"]
    held = _step(host, "Registry holds the toolchain")
    assert held["if"].startswith(
        "github.event_name == 'push' && github.ref == 'refs/heads/main' && "
    )
    assert (
        _step(host, "Toolchain to publish")["if"]
        == "steps.held.outputs.held == 'false'"
    )
    # Under its key, linked to the repository, whose visibility it
    # takes.
    registry, _ = _published(tmp_path, Repository())
    assert (artifact(registry, TOOLCHAIN_REFERENCE) / TOOLCHAIN_ARCHIVE).is_file()
    pushed = (tmp_path / "oras.args").read_text(encoding="utf-8").splitlines()
    assert f"org.opencontainers.image.source=https://github.com/{REPOSITORY}" in pushed


@spec(
    CAPABILITY,
    "Workflows cancel only their own superseded runs",
    "Re-run of an older run",
)
def test_a_rerun_waits_for_the_newer_run() -> None:
    workflow = _workflow()
    concurrency = workflow["concurrency"]
    profile = workflow["env"]["ORBYT_PROFILE"]
    assert concurrency["group"] == "build-${{ github.ref }}-" + profile
    assert concurrency["cancel-in-progress"] == "${{ github.run_attempt == '1' }}"


@spec(
    CAPABILITY,
    "Workflows cancel only their own superseded runs",
    "Weekly audit and a push",
)
def test_the_weekly_audit_and_a_push_run_apart() -> None:
    check = WORKFLOWS / "check.yml"
    assert {"push", "schedule"} <= _triggers(check).keys()
    assert "${{ github.event_name }}" in _workflow(check)["concurrency"]["group"]


def _documents_tests_read() -> list[str]:
    return sorted(
        {
            f"docs/{name}"
            for module in TESTS_DIR.rglob("*.py")
            for name in DOCUMENT.findall(module.read_text(encoding="utf-8"))
        }
    )


@spec(CAPABILITY, "Documents that tests read run the tests", "A document a test reads")
@pytest.mark.parametrize("event", ["push", "pull_request"])
def test_a_document_a_test_reads_runs_the_build(event: str) -> None:
    documents = _documents_tests_read()
    assert documents
    paths = _triggers()[event]["paths"]
    assert paths[paths.index("!**/*.md") + 1 :] == documents


@spec(CAPABILITY, "Documents that tests read run the tests", "A document no test reads")
@pytest.mark.parametrize("event", ["push", "pull_request"])
def test_other_documentation_does_not_run_the_build(event: str) -> None:
    paths = _triggers()[event]["paths"]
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
    (installer,) = [
        step
        for step in yaml.safe_load(NIX.read_text(encoding="utf-8"))["runs"]["steps"]
        if "uses" in step
    ]
    # Its commit names the release of Nix and the installer's SHA-256
    # (every action is pinned to a commit: below).
    assert installer["uses"].startswith("cachix/install-nix-action@")
    assert not {"install_url", "install_sha256"} & set(installer.get("with", {}))
    for path in WORKFLOWS.glob("*.yml"):
        for name, job in _workflow(path)["jobs"].items():
            steps = job.get("steps", [])
            uses = [step.get("uses", "") for step in steps]
            assert [
                use
                for use in uses
                if "nix" in use.lower() and use != "./.github/actions/nix"
            ] == [], f"{path.name}: {name}"
            runs_nix = any(re.search(r"\bnix\b", step.get("run", "")) for step in steps)
            assert runs_nix == ("./.github/actions/nix" in uses), f"{path.name}: {name}"


def _action_files() -> list[Path]:
    """Return the workflows and the repository's own actions."""
    return [*sorted(WORKFLOWS.glob("*.yml")), *sorted(ACTIONS.glob("*/action.yml"))]


def _dependabot(ecosystem: str) -> JSONObject:
    """Return what Dependabot updates of one package ecosystem."""
    config = yaml.safe_load(DEPENDABOT.read_text(encoding="utf-8"))
    (update,) = [
        update
        for update in config["updates"]
        if update["package-ecosystem"] == ecosystem
    ]
    return cast("JSONObject", update)


@spec(CAPABILITY, "Every action pinned to a commit", "Actions the workflows use")
def test_every_action_is_pinned_to_a_commit() -> None:
    pinned = []
    for path in _action_files():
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
    actions = _dependabot("github-actions")
    assert set(actions["directories"]) == {"/", "/.github/actions/*"}
    assert actions["cooldown"]["default-days"] >= 7


@spec(CAPABILITY, "The locks proposed weekly", "Dependabot's updates of the locks")
def test_the_locks_are_proposed_weekly() -> None:
    # The flake's inputs and the tests' packages move as the actions do:
    # once a week, in one pull request each, what has been out a week.
    for ecosystem, directory in (("nix", "/"), ("uv", "/tests")):
        update = _dependabot(ecosystem)
        assert update["directory"] == directory, ecosystem
        assert update["schedule"]["interval"] == "weekly", ecosystem
        assert update["cooldown"]["default-days"] >= 7, ecosystem
        (group,) = update["groups"].values()
        assert group["patterns"] == ["*"], ecosystem


@spec(CAPABILITY, "No credential left in a checkout", "Checkouts of the workflows")
def test_no_checkout_keeps_a_credential() -> None:
    checkouts = [
        (f"{path.name}: {name}", step)
        for path in WORKFLOWS.glob("*.yml")
        for name, job in _workflow(path)["jobs"].items()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("actions/checkout@")
    ]
    assert checkouts
    for where, step in checkouts:
        assert step["with"]["persist-credentials"] is False, where
        assert "token" not in step["with"], where


def _modules(path: Path) -> list[Path]:
    """Return the test modules a suite's path selects.

    They are a directory's modules, or the module itself.
    """
    assert path.exists(), (
        f"a suite names {path.relative_to(TESTS_DIR)}, which does not exist"
    )
    return sorted(path.glob("test_*.py")) if path.is_dir() else [path]


def _suites() -> list[dict[str, str]]:
    """Return the system test job's suites."""
    jobs = _workflow()["jobs"]
    return cast(
        "list[dict[str, str]]", jobs["system-test"]["strategy"]["matrix"]["suite"]
    )


def _selections(path: str) -> list[str]:
    """Return what a suite's path selects, relative to the tests.

    A directory selects its modules, a module itself, and
    ``module::test`` that test of the module, which must define it.
    """
    module, separator, test = path.partition("::")
    found = [
        f"{found.relative_to(TESTS_DIR).as_posix()}{separator}{test}"
        for found in _modules(TESTS_DIR / module)
    ]
    if test:
        assert f"def {test}(" in (TESTS_DIR / module).read_text(encoding="utf-8"), (
            f"a suite names {path}, which does not exist"
        )
    return found


def _selected() -> Counter[tuple[str, str]]:
    """Return how often each module or test runs against each backend.

    A suite runs against sing-box unless it names another backend.
    """
    return Counter(
        (selection, suite.get("backend", SING_BOX))
        for suite in _suites()
        for path in suite["paths"].split()
        for selection in _selections(path)
    )


@spec(CAPABILITY, "System tests within job time limits", "Every test in one job")
def test_every_test_module_runs_in_one_job() -> None:
    selected = _selected()
    modules = {
        module.relative_to(TESTS_DIR).as_posix()
        for module in TESTS_DIR.glob("*/test_*.py")
    }
    under_sing_box = {
        selection for selection, backend in selected if backend == SING_BOX
    }
    assert sorted(modules - under_sing_box) == [], "test modules no suite runs"
    # Twice: a selection two suites make, or a test whose whole module
    # runs against the same backend.
    assert (
        sorted(
            f"{selection} against {backend}"
            for (selection, backend), count in selected.items()
            if count > 1
            or (
                "::" in selection
                and (selection.partition("::")[0], backend) in selected
            )
        )
        == []
    ), "run twice"


@spec(
    CAPABILITY,
    "System tests within job time limits",
    "The proxy's tests against each backend",
)
def test_the_proxy_s_tests_run_against_each_backend() -> None:
    selected = _selected()
    under_honk = sorted(selection for selection, backend in selected if backend == HONK)
    assert under_honk == sorted(PROXY_TESTS)
    assert {backend for _, backend in selected} == {SING_BOX, HONK}
    # The job hands each suite's backend to the tests.
    env = _workflow()["jobs"]["system-test"]["env"]
    assert env["ORBYT_PROXY_BACKEND"] == "${{ matrix.suite.backend || 'sing-box' }}"


RESULTS = ("success", "failure", "cancelled", "skipped")


# The drill check's runs, by the flag that tells each.
RUNS = frozendict(
    {"push": (), "pull request": ("--pull-request",), "bump": ("--bump-pull-request",)}
)


def _drill_check_passes(run: str, system_test: str, sign: str, drill: str) -> bool:
    """Return what the drill check is to decide, as the spec states it.

    A bump's pull request builds nothing and passes; otherwise the
    system tests and every drill passed, or, on a push alone, signing
    and with it every drill did not run.
    """
    if run == "bump":
        return True
    skipped = run == "push" and sign == drill == "skipped"
    return system_test == "success" and (drill == "success" or skipped)


@spec(CAPABILITY, "The workflows run recipes", "The drill check's decision")
def test_the_drill_check_decides_from_the_results(
    subtests: pytest.Subtests,
) -> None:
    for run, flags in RUNS.items():
        with subtests.test(run=run):
            decided = {
                results: process.result(
                    REPO_DIR / "scripts" / "drill-check.sh", *flags, *results
                ).returncode
                == 0
                for results in itertools.product(RESULTS, repeat=3)
            }
            assert [
                results
                for results, passed in decided.items()
                if passed != _drill_check_passes(run, *results)
            ] == []


@spec(CAPABILITY, "The emulator built once per run", "A run's test jobs")
def test_every_job_that_emulates_takes_the_run_s_emulator(tmp_path: Path) -> None:
    jobs = _workflow()["jobs"]
    host = jobs["host-toolchain"]
    assert host["outputs"]["emulator"] == "${{ steps.emulator-key.outputs.key }}"
    assert any("just emulator-pack" in step.get("run", "") for step in host["steps"])
    # The test environment's shell holds the emulator: a job imports the
    # run's before its first use of it.
    emulating = []
    for name, job in jobs.items():
        runs = _runs(job)
        uses = [index for index, run in enumerate(runs) if "nix develop -c" in run]
        if not uses:
            continue
        emulating.append(name)
        imports = [index for index, run in enumerate(runs) if "emulator-unpack" in run]
        assert imports, name
        assert imports[0] < uses[0], name
        assert "host-toolchain" in job["needs"], name
    assert sorted(emulating) == ["drill", "firmware", "system-test"]
    # The prune keeps the newest emulator of the run's ref, which the
    # run's test jobs restore while it runs.
    repository = Repository()
    repository.cache(MAIN, "toolchain-1")
    for build in ("old", "new"):
        repository.cache(MAIN, f"emulator-{build}")
    result, left = run_script(
        tmp_path, repository, "cache-prune.sh", "toolchain-1", ref=MAIN
    )
    assert result.returncode == 0, result.stderr
    assert sorted(key for _, key in left) == ["emulator-new", "toolchain-1"]


def _prepares_its_runner(job: JSONObject) -> bool:
    """Return whether a job prepares its runner.

    Preparing the runner makes the work volume.
    """
    return any(
        step.get("uses") == "./.github/actions/nix"
        and step.get("with", {}).get("prepare-runner") is True
        for step in job.get("steps", [])
    )


@spec(
    CAPABILITY,
    "The work volume only where a job makes it",
    "A job that does not prepare its runner",
)
def test_only_a_job_that_prepares_its_runner_names_the_work_volume() -> None:
    # The sign job of run 48556483777 had ORBYT_WORKDIR from the
    # workflow, with no work volume behind it, and release-sign stopped
    # at its first scratch directory.
    prepared = []
    for path in WORKFLOWS.glob("*.yml"):
        workflow = _workflow(path)
        assert not set(workflow.get("env", {})) & set(WORK_VOLUME), path.name
        for name, job in workflow["jobs"].items():
            text = yaml.safe_dump(job)
            names = any(variable in text for variable in WORK_VOLUME)
            assert names == _prepares_its_runner(job), f"{path.name}: {name}"
            if names:
                assert "ORBYT_WORKDIR" in job.get("env", {}), f"{path.name}: {name}"
                prepared.append(name)
    assert sorted(prepared) == ["drill", "firmware", "host-toolchain", "system-test"]


@spec(CAPABILITY, "A weekly build under UBSan", "The weekly run")
def test_the_weekly_run_builds_and_tests_the_ubsan_profile() -> None:
    workflow = _workflow()
    (schedule,) = _triggers()["schedule"]
    assert WEEKLY.match(schedule["cron"]), schedule
    profile = workflow["env"]["ORBYT_PROFILE"]
    assert profile.startswith("${{ github.event_name == 'schedule' && 'ubsan' || "), (
        profile
    )
    inputs = _triggers()["workflow_dispatch"]["inputs"]
    assert inputs["profile"]["options"] == ["ci", "ubsan"]
    # Every step that builds or tests a profile names the run's, but the
    # drill, which runs for ci alone and tests its own base.
    jobs = workflow["jobs"]
    named = {
        (name, found)
        for name in ("host-toolchain", "firmware", "system-test")
        for run in _runs(jobs[name])
        for found in PROFILE_COMMANDS.findall(run)
    }
    assert {found for _, found in named} == {PROFILE_VARIABLE}, named
    assert {name for name, _ in named} == {"host-toolchain", "firmware", "system-test"}
    uploaded = _step(jobs["firmware"], "Upload unsigned firmware")["with"]["path"]
    assert uploaded.endswith("/${{ env.ORBYT_PROFILE }}")
    downloaded = next(
        step
        for step in jobs["system-test"]["steps"]
        if step.get("uses", "").startswith("actions/download-artifact@")
    )
    assert downloaded["with"]["path"] == uploaded
    # Every suite, as for ci: the suites name no profile.
    assert "profile" not in str(jobs["system-test"]["strategy"]["matrix"])


@spec(CAPABILITY, "A weekly build under UBSan", "Nothing kept from a ubsan run")
def test_a_ubsan_run_keeps_nothing() -> None:
    jobs = _workflow()["jobs"]
    firmware = jobs["firmware"]
    # Both saves follow the room, which a ubsan run does not ask for.
    assert _step(firmware, "Room for the caches")["if"].endswith(f"&& {CI_ONLY[0]}")
    for name in ("Save download cache", "Save compiler cache"):
        assert "steps.room.outputs.save == 'true'" in _step(firmware, name)["if"], name
    assert _step(firmware, "Image audit")["if"] == CI_ONLY[0]
    # The prune and the signing, and what follows the signing.
    for name in ("caches", "sign"):
        assert "host-toolchain" in jobs[name]["needs"], name
        assert jobs[name]["if"].endswith(CI_ONLY[1]), name
    drill = jobs["drill"]
    assert "sign" in drill["needs"]
    # Without a condition of its own, a job needs its needs' success.
    condition = drill.get("if")
    assert condition is None or "needs.sign.result == 'success'" in condition
    assert "drill" in jobs["publish"]["needs"]
    host = jobs["host-toolchain"]
    assert host["outputs"]["profile"] == "${{ env.ORBYT_PROFILE }}"


@spec(CAPABILITY, "A weekly build under UBSan", "The weekly run and a push to main")
def test_the_weekly_run_and_a_push_run_apart() -> None:
    workflow = _workflow()
    group = workflow["concurrency"]["group"]
    # The group names the profile as env does: a group cannot read env.
    assert group.endswith("-" + workflow["env"]["ORBYT_PROFILE"])
    assert "github.event_name == 'schedule' && 'ubsan'" in group


@spec(
    CAPABILITY,
    "A weekly build under UBSan",
    "A ubsan run on a pull request's branch",
)
def test_a_ubsan_run_reports_its_drill_check_apart() -> None:
    workflow = _workflow()
    # The job's name reads the profile as env does, which a name cannot
    # read: a ubsan run's drill check is never main's required check.
    profile = workflow["env"]["ORBYT_PROFILE"]
    expression = profile.removeprefix("${{ ").removesuffix(" }}")
    name = workflow["jobs"]["upgrade-drill"]["name"]
    assert name.startswith(
        f"${{{{ ({expression}) == 'ubsan' && 'upgrade-drill of the ubsan build' || "
    ), name


@spec(
    CAPABILITY,
    "The build workflow's variables named for the project",
    "The run's profile in a variable of its own",
)
def test_the_run_s_variables_are_the_project_s() -> None:
    # The workflow's own variables reach every step, OpenWrt's make
    # among them, which takes some of its variables from the
    # environment: a PROFILE of ci chose a device profile of that name,
    # and no image.
    names = set(_workflow()["env"])
    assert names, "the workflow names the run's profile"
    assert {name for name in names if not name.startswith("ORBYT_")} == set()
