"""build/boards: each board is described once, built from one tree."""

import json
import os
import shutil
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.boards import BOARDS_DIR, Description, load_all
from orbyt_tests.model.builds import (
    build_dirs,
    builds_beside,
    openwrt_tree,
    read_manifest,
)
from orbyt_tests.model.checks import boards as board_schema
from orbyt_tests.model.data import read_json
from orbyt_tests.model.outputs import sha256
from orbyt_tests.model.repository import REPO_DIR, TESTS_DIR, repository_files
from orbyt_tests.model.workflows import Workflow

if TYPE_CHECKING:
    from pathlib import Path

CAPABILITY = "build/boards"
FIXTURES = TESTS_DIR / "fixtures"
# What the board facts must stay out of, and the places they belong
# instead: the descriptions and each board's own U-Boot fragments.
SEARCHED = (
    "scripts",
    "config",
    "feed",
    "files",
    "nix",
    "patches",
    "tests",
    "uboot",
    ".github",
)
SEARCHED_FILES = ("justfile", "flake.nix")
# The recipes that build or test a board.
BOARD_RECIPES = ("build", "config", "test", "drill-base")
DOWNLOAD = "actions/download-artifact"
IMAGES = ("*-factory.img.gz", "*-sysupgrade.tar.gz")


@spec(CAPABILITY, "A board's facts in its description", "A malformed description")
def test_a_malformed_description_is_named(tmp_path: Path) -> None:
    boards = tmp_path / "boards"
    shutil.copytree(BOARDS_DIR, boards)
    description = read_json(boards / "r6s.json", Description).model_dump(mode="json")
    del description["cpu"]
    description["emulator"]["cores"] = "eight"
    (boards / "r6s.json").write_text(json.dumps(description), encoding="utf-8")
    missing, mistyped = board_schema.problems(boards)
    assert missing.endswith("r6s.json: cpu: Field required")
    assert "r6s.json: emulator.cores:" in mistyped


@spec(
    CAPABILITY,
    "Boards named in their descriptions alone",
    "No board named outside its description",
)
def test_no_board_is_named_outside_its_description() -> None:
    boards = load_all()
    facts = {
        fact.lower()
        for board in boards
        for fact in (
            board.device,
            board.board_name,
            board.soc.compatible,
            board.soc.compatible.split(",")[-1],
        )
    }
    fragments = {
        f"uboot/board-{board.id}.{kind}"
        for board in boards
        for kind in ("env", "config")
    }
    # The files the tests keep as a build and a release wrote them name
    # the board.
    recorded = f"{FIXTURES.relative_to(REPO_DIR).as_posix()}/"
    listed = repository_files(*SEARCHED, *SEARCHED_FILES)
    naming = {}
    for name in sorted(set(listed) - fragments):
        path = REPO_DIR / name
        if not path.is_file() or name.startswith(recorded):
            continue
        text = path.read_bytes().decode(errors="replace").lower()
        if found := sorted(fact for fact in facts if fact in text):
            naming[name] = found
    assert naming == {}


@spec(CAPABILITY, "Supported boards", "Every board goes through the pipeline")
def test_every_board_goes_through_the_pipeline() -> None:
    listed = process.run(REPO_DIR / "scripts" / "boards.sh")
    assert json.loads(listed) == [board.id for board in load_all()]
    # The host stage lists the boards, as just boards prints them...
    plan = Workflow.load("host").jobs["plan"]
    assert "just boards" in plan.step("Boards and suites")["run"]
    # ...and each board is built, tested and drilled on its own.
    build = Workflow.load("build")
    for name in ("firmware", "system-test", "drill"):
        job = build.jobs[name]
        assert job.definition["with"]["boards"] == "${{ needs.host.outputs.boards }}"
        assert job.called is not None
        (stage,) = Workflow.load(job.called).jobs.values()
        matrix = stage.definition["strategy"]["matrix"]
        assert matrix["board"] == "${{ fromJSON(inputs.boards) }}", name

    # One sign job takes every board's build, and publish every signed
    # one, once every board's drill passed.
    upload = build.run_jobs["firmware/firmware"].step("Unsigned firmware")
    assert upload["with"]["name"] == "firmware-unsigned-${{ matrix.board }}"
    (unsigned,) = build.jobs["sign"].using(DOWNLOAD)
    assert unsigned["with"]["pattern"] == "firmware-unsigned-*"
    (signed,) = build.jobs["publish"].using(DOWNLOAD)
    assert signed["with"]["name"] == "firmware-signed"
    assert "drill" in build.jobs["publish"].needs


@spec(CAPABILITY, "One build per board from one tree", "Build an unknown board")
@pytest.mark.parametrize("recipe", BOARD_RECIPES)
def test_an_unknown_board_is_refused(recipe: str, tmp_path: Path) -> None:
    result = process.result(
        "just",
        "--justfile",
        REPO_DIR / "justfile",
        recipe,
        "nope",
        env={**os.environ, "ORBYT_WORKDIR": str(tmp_path)},
    )
    known = " ".join(board.id for board in load_all())
    assert result.returncode != 0
    assert f"no board 'nope' (boards: {known})" in result.stderr
    assert list(tmp_path.iterdir()) == []


@pytest.mark.build_tree
@spec(CAPABILITY, "One build per board from one tree", "Two boards in one tree")
def test_boards_build_apart(build_output: Path) -> None:
    tree = openwrt_tree()
    # Each board's build beside this one, or this one alone where the
    # tree holds no other (CI's firmware job builds one board): what
    # each shows is its own board's and no other's. A build whose
    # directories were deleted since, as a ubsan build's may be, is no
    # longer in the tree.
    builds = [
        (board, build)
        for board, build in builds_beside(build_output)
        if build_dirs(build)
    ]
    assert build_output in {build for _, build in builds}
    variants = {board.uboot.variant for board in load_all()}
    for board, build in builds:
        manifest = read_manifest(build)
        assert manifest.board == board.id
        # Its own build and staging directories, and its own output
        # directory, named after the board, and its profile when that
        # profile has seeds of its own for the boards...
        name = manifest.build
        assert name in {board.id, f"{board.id}_{manifest.profile}"}
        config = (build / "diffconfig").read_text(encoding="utf-8").splitlines()
        assert f'CONFIG_BUILD_SUFFIX="{name}"' in config
        assert any(
            line.startswith("CONFIG_BINARY_FOLDER=") and line.endswith(f'/bin/{name}"')
            for line in config
        ), name
        # ...which hold its build objects alone: its own U-Boot, no
        # other board's...
        (build_dir,) = build_dirs(build)
        built = {
            variant
            for variant in variants
            if (build_dir / f"u-boot-{variant}").is_dir()
        }
        assert built == {board.uboot.variant}
        # ...and its own images alone, still the ones of its manifest
        # while the tree's last build of the board was of this profile.
        (targets,) = (tree / "bin" / name / "targets").glob("*/*")
        images = {path.name for pattern in IMAGES for path in targets.glob(pattern)}
        assert len(images) == len(IMAGES), (board.id, images)
        assert all(f"-{board.device}-" in name for name in images), images
        if (targets / "config.buildinfo").read_text(encoding="utf-8") == (
            build / "diffconfig"
        ).read_text(encoding="utf-8"):
            assert {name: sha256(targets / name) for name in images} == {
                name: manifest.files[f"targets/{name}"] for name in images
            }, board.id
