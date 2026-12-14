"""The fixtures of the build under test, as data (module-boundaries D6).

The emulator boots the build that emu-prepare recorded in its directory;
its manifest names the board and the profile. The session signs that
build with release keys of its own (the script CI signs releases with),
and its router trusts those keys instead of the image's, as a release
image trusts the release keys: upgrades and packages are the build's,
signed. In the drill's base (profile drill-base) the emulator boots the
latest stable release, and the build signed is the run's own beside it,
the drill's candidate (general-tests D2). The upgrade drill of main and
the bump branches (r4s-release-pipeline D5) instead names the
production-signed candidate in $ORBYT_SIGNED; then nothing is signed
here and the image's own trust anchors decide.
"""

import os
from pathlib import Path

import pytest

from orbyt_tests.model import boards
from orbyt_tests.model.data import read_json
from orbyt_tests.model.keys import Keys, sign
from orbyt_tests.model.outputs import (
    MANIFEST_FILE,
    SOURCE_FILE,
    EmulationSource,
    Manifest,
)

# The signed build's upgrade image, among its files.
SIGNED_UPGRADE = "targets/*-sysupgrade.tar.gz"
SIGNED_ENV = "ORBYT_SIGNED"
# The emulator's files, which scripts/test.sh makes and names.
EMULATION_ENV = "ORBYT_EMU_DIR"
# The drill's base, which scripts/drill-base.sh makes beside the build
# the drill upgrades to, and that build's profile.
DRILL_BASE = "drill-base"
CANDIDATE = "ci"


@pytest.fixture(scope="session")
def emulation_dir() -> Path:
    """Return the directory emu-prepare made from the image under test.

    scripts/test.sh passes it in; a test run without it fails at once,
    saying where it runs (unit-tests-early D3).
    """
    directory = os.environ.get(EMULATION_ENV, "")
    if not directory:
        pytest.fail(
            f"{EMULATION_ENV} is not set: a test of a build runs under"
            " 'just test <board> [profile]'; 'just unit-test' runs the unit"
            " tests that need none",
            pytrace=False,
        )
    return Path(directory)


@pytest.fixture(scope="session")
def emulation_source(emulation_dir: Path) -> EmulationSource:
    """Return what emu-prepare recorded about the emulator's files."""
    return read_json(emulation_dir / SOURCE_FILE, EmulationSource)


@pytest.fixture(scope="session")
def build_output(emulation_source: EmulationSource) -> Path:
    """Return the output directory of the build the emulator boots."""
    return emulation_source.build


@pytest.fixture(scope="session")
def manifest(build_output: Path) -> Manifest:
    """Return the manifest of the build under test."""
    return read_json(build_output / MANIFEST_FILE, Manifest)


@pytest.fixture(scope="session")
def board(manifest: Manifest) -> boards.Board:
    """Return the build's board, as its manifest names it."""
    return boards.load(manifest.board)


@pytest.fixture(scope="session")
def profile(manifest: Manifest) -> str:
    """Return the build's profile, as its manifest names it."""
    return manifest.profile


@pytest.fixture(scope="session")
def candidate_output(build_output: Path, profile: str) -> Path:
    """Return the output directory of the build upgrades go to.

    That is the build under test; in the drill's base, the run's own
    build beside it.
    """
    return build_output.parent / CANDIDATE if profile == DRILL_BASE else build_output


@pytest.fixture(scope="session")
def release_keys(tmp_path_factory: pytest.TempPathFactory) -> Keys | None:
    """Return the session's release keys, or None for a signed build.

    $ORBYT_SIGNED names the signed build.
    """
    if os.environ.get(SIGNED_ENV, ""):
        return None
    return Keys.make(tmp_path_factory.mktemp("keys"))


@pytest.fixture(scope="session")
def signed_repo(
    candidate_output: Path,
    release_keys: Keys | None,
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    """Return the build upgrades go to, signed with the session's keys.

    With no session keys, $ORBYT_SIGNED names the signed build.
    """
    if release_keys is None:
        return Path(os.environ[SIGNED_ENV])
    return sign(
        candidate_output, tmp_path_factory.mktemp("signed") / "build", release_keys
    )


@pytest.fixture(scope="session")
def signed_boards(
    board: boards.Board, signed_repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    """Return the signed builds as the sign job hands them on.

    The directory holds this board's build, named after it.
    """
    directory = tmp_path_factory.mktemp("boards")
    (directory / board.id).symlink_to(signed_repo)
    return directory


@pytest.fixture(scope="session")
def upgrade_image(signed_repo: Path) -> Path:
    """Return the signed single-slot upgrade image of the build."""
    (image,) = signed_repo.glob(SIGNED_UPGRADE)
    return image
