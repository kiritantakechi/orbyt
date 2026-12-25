"""build/ci: the build caches, and main's toolchains in the registry.

Main's runs delete the caches of merged branches and closed pull
requests, branch runs save caches only within the quota's room, and
main's toolchains stay in the registry, attested. The scripts run
against a stand-in gh and oras (orbyt_tests.model.github).
"""

import hashlib
import os
import re
import shutil
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.fake_oras import artifact
from orbyt_tests.model.github import HEAD, MAIN, REPOSITORY, Repository, run_script
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.workflows import Workflow, action_steps, all_jobs

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path

CAPABILITY = "build/ci"
MIB = 1024 * 1024
# The condition of what main's pushes alone do.
ON_MAIN = "github.event_name == 'push' && github.ref == 'refs/heads/main' && "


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
    # board's, and saves them only within that room.
    firmware = Workflow.load("firmware").jobs["firmware"]
    saving = firmware.step("Save build caches")["with"]
    assert saving["savers"] == "${{ strategy.job-total }}"
    steps = action_steps("build-caches")
    (room,) = [step for step in steps if step.get("id") == "room"]
    assert room["env"]["ORBYT_CACHE_SAVERS"] == "${{ inputs.savers }}"
    assert '${DOWNLOADS:+"$DOWNLOADS"} "$ORBYT_WORKDIR/compiler-cache"' in room["run"]
    saves = [
        step for step in steps if step.get("uses", "").startswith("actions/cache/save@")
    ]
    assert len(saves) == 2
    assert all(
        step["if"].startswith("steps.room.outputs.save == 'true'") for step in saves
    )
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
    # A package's own build fetches its crates and npm packages, so a
    # build that passed alone is known to have fetched them all.
    firmware = Workflow.load("firmware").jobs["firmware"]
    build = firmware.step("Build firmware")
    save = firmware.step("Save build caches")
    assert save["if"].startswith("always() && ")
    assert save["with"]["downloads"] == (
        f"${{{{ steps.{build['id']}.outcome == 'success' }}}}"
    )
    (saved,) = [
        step
        for step in action_steps("build-caches")
        if step.get("uses", "").startswith("actions/cache/save@")
        and step["with"]["path"].endswith("/dl")
    ]
    assert saved["if"].endswith(" && inputs.downloads == 'true'")


# Files that name a source the build fetches, and some that name none.
NAMING_SOURCES = (
    "upstream.lock",
    "crates/Cargo.lock",
    "patches/packages/0001-move-a-source.patch",
    "feed/devel/cargo.mk",
    "feed/devel/linker/Makefile",
    "feed/net/proxy/Makefile",
    "feed/net/proxy/patches/001-move-a-lockfile.patch",
)
NAMING_NONE = ("feed/net/proxy/files/proxy.init", "crates/src/main.rs", "README.md")


def _download_key(root: Path) -> str:
    return process.run(root / "scripts" / "download-key.sh")


@spec(CAPABILITY, "Every file that names a source in the key", "A source moved")
def test_the_download_cache_s_key_covers_what_names_a_source(tmp_path: Path) -> None:
    shutil.copytree(REPO_DIR / "scripts", tmp_path / "scripts")
    for name in (*NAMING_SOURCES, *NAMING_NONE):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("as it was\n", encoding="utf-8")
    key = _download_key(tmp_path)
    for name in NAMING_NONE:
        (tmp_path / name).write_text("changed\n", encoding="utf-8")
    assert _download_key(tmp_path) == key
    keys = {key}
    for name in NAMING_SOURCES:
        (tmp_path / name).write_text("changed\n", encoding="utf-8")
        keys.add(_download_key(tmp_path))
    assert len(keys) == 1 + len(NAMING_SOURCES)


@spec(
    CAPABILITY,
    "The tests' environment cached whole",
    "An environment that does not build",
)
def test_the_tests_environment_is_saved_once_it_is_built() -> None:
    restore, build, save = action_steps("uv-cache")
    # A step without always() runs only when those before it passed.
    for step in (build, save):
        assert step["if"] == f"steps.{restore['id']}.outputs.cache-hit != 'true'"
    assert "uv sync --locked --project tests && " in build["run"]
    assert save["with"]["path"] == restore["with"]["path"]
    assert save["with"]["key"] == (
        f"${{{{ steps.{restore['id']}.outputs.cache-primary-key }}}}"
    )


# A toolchain's key, as scripts/toolchain-key.sh prints it.
TOOLCHAIN_KEY = "toolchain-" + "0" * 64
# Where the registry keeps it.
TOOLCHAIN_REFERENCE = f"ghcr.io/{REPOSITORY}/toolchain:{TOOLCHAIN_KEY}"
# The archive's name in the registry's artifact.
TOOLCHAIN_ARCHIVE = "toolchain-cache.tar.zst"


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
    # The registry is asked only when the cache lost it. The host stage
    # then builds none of it, and saves it for the run's firmware jobs.
    (pull,) = [step for step in action_steps("toolchain") if "run" in step]
    assert pull["if"] == "steps.cache.outputs.cache-hit != 'true'"
    assert "just toolchain-pull" in pull["run"]
    host = Workflow.load("host").jobs["toolchain"]
    caches = host.step("Restore build caches")
    assert caches["if"] == (
        "steps.toolchain.outputs.cached != 'true'"
        " && steps.toolchain.outputs.published != 'true'"
    )
    assert host.step("Build tools and toolchains")["if"] == (
        f"steps.{caches['id']}.outcome == 'success'"
    )
    assert host.step("Save toolchain")["if"] == (
        "steps.toolchain.outputs.cached != 'true'"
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
    jobs = all_jobs()
    writers = [
        name
        for name, job in jobs.items()
        if job.definition.get("permissions", {}).get("packages") == "write"
    ]
    assert writers == ["build/toolchain-publish"]
    publisher = jobs["build/toolchain-publish"]
    assert publisher.condition.startswith(ON_MAIN)
    assert publisher.needs == ["host"]
    # It builds nothing: no prepared runner, and one recipe, the push.
    (recipe,) = [command for command in publisher.commands if "just " in command]
    assert "just toolchain-push" in recipe
    assert not publisher.prepares_runner
    # The archive it publishes is the one it attested first.
    steps = publisher.own_steps
    (attest,) = publisher.using("actions/attest")
    publish = publisher.step("Publish")
    assert steps.index(attest) < steps.index(publish)
    archive = attest["with"]["subject-path"]
    assert archive.replace("${{ runner.temp }}", "$RUNNER_TEMP") in publish["run"]
    # The host stage hands it over on main alone, when the registry
    # lacks it.
    host = jobs["host/toolchain"]
    held = host.step("Registry holds the toolchain")
    assert held["if"].startswith(ON_MAIN)
    assert host.step("Toolchain to publish")["if"] == (
        f"steps.{held['id']}.outputs.held == 'false'"
    )
    # Under its key, linked to the repository, whose visibility it
    # takes.
    registry, _ = _published(tmp_path, Repository())
    assert (artifact(registry, TOOLCHAIN_REFERENCE) / TOOLCHAIN_ARCHIVE).is_file()
    pushed = (tmp_path / "oras.args").read_text(encoding="utf-8").splitlines()
    assert f"org.opencontainers.image.source=https://github.com/{REPOSITORY}" in pushed


@spec(CAPABILITY, "The emulator built once per run", "A run's test jobs")
def test_every_job_that_emulates_takes_the_run_s_emulator(tmp_path: Path) -> None:
    jobs = all_jobs()
    packing = [
        name
        for name, job in jobs.items()
        if any("just emulator-pack" in command for command in job.commands)
    ]
    assert packing == ["host/emulator"]
    # Built or restored, the host stage's is an artifact of the run,
    # which the import takes, and nothing evicts while the run goes on.
    (handed,) = jobs["host/emulator"].using("actions/upload-artifact")
    taken, unpacked = action_steps("emulator")
    assert all("if" not in step for step in (handed, taken, unpacked))
    assert taken["uses"].startswith("actions/download-artifact@")
    assert taken["with"] == {key: handed["with"][key] for key in ("name", "path")}
    # The test environment's shell holds the emulator: a job imports the
    # run's before its first use of it.
    for run in ("build", "ubsan"):
        workflow = Workflow.load(run)
        emulating = set()
        for name, job in workflow.run_jobs.items():
            uses = [
                index
                for index, command in enumerate(job.commands)
                if "nix develop -c" in command
            ]
            if not uses:
                continue
            emulating.add(name)
            imports = [
                index
                for index, command in enumerate(job.commands)
                if "just emulator-unpack" in command
            ]
            assert imports, name
            assert imports[0] < uses[0], name
        for caller in {name.partition("/")[0] for name in emulating}:
            assert "host" in workflow.jobs[caller].needs, caller
        assert {"firmware/firmware", "system-test/system-test"} <= emulating
    # The prune keeps the newest emulator of the run's ref, which the
    # next run's host stage restores.
    repository = Repository()
    repository.cache(MAIN, "toolchain-1")
    for build in ("old", "new"):
        repository.cache(MAIN, f"emulator-{build}")
    result, left = run_script(
        tmp_path, repository, "cache-prune.sh", "toolchain-1", ref=MAIN
    )
    assert result.returncode == 0, result.stderr
    assert sorted(key for _, key in left) == ["emulator-new", "toolchain-1"]


@spec(
    CAPABILITY,
    "The emulator built once per run",
    "A tool that no binary cache holds",
)
def test_the_emulator_brings_every_tool_built_here() -> None:
    files = {
        path.stem: path.read_text(encoding="utf-8")
        for path in (REPO_DIR / "nix").glob("*.nix")
    }

    def imported(text: str) -> set[str]:
        return set(re.findall(r"import \./([\w-]+)\.nix", text))

    # A package of nixpkgs changed, or one of a source of its own.
    built = {
        name
        for name, text in files.items()
        if re.search(r"\b(?:overrideAttrs|mkDerivation)\b", text)
    }
    own = re.search(
        r"^  own = \[\n.*?^  \];$", files["test-tools"], re.MULTILINE | re.DOTALL
    )
    assert own is not None
    packed = imported(own[0])
    assert "qemu" in packed
    # The quality shell, which every job enters, builds its own tools.
    in_every_shell = imported(files["quality-tools"])
    assert built & imported(files["test-tools"]) == packed | (built & in_every_shell)
    flake = (REPO_DIR / "flake.nix").read_text(encoding="utf-8")
    assert "(import ./nix/test-tools.nix { inherit pkgs unstable; }).own;" in flake
