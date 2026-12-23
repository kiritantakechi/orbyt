"""How a profile's seeds compose (scripts/lib/seeds.sh)."""

import re
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.boards import load_all
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.shell import awk_program, library

if TYPE_CHECKING:
    from pathlib import Path

PROFILES = tuple(
    line.split(":")[0]
    for line in (REPO_DIR / "config" / "profiles")
    .read_text(encoding="utf-8")
    .splitlines()
    if line and not line.startswith("#")
)


def _compose(profile: str, board: str, tmp_path: Path) -> str:
    """Return compose_seeds' seed for ``profile`` and ``board``.

    The result is "" when there is none.
    The tree is ``tmp_path``'s openwrt.
    """
    tree = tmp_path / "openwrt"
    tree.mkdir(exist_ok=True)
    output = tmp_path / f"{profile}-{board or 'neutral'}.config"
    result = library(
        "seeds", 'compose_seeds "$@"', str(tree), profile, board, str(output)
    )
    assert result.returncode == 0, result.stderr
    return output.read_text(encoding="utf-8")


def _options(seed: str) -> list[str]:
    """Return the option each line of ``seed`` sets, in order."""
    return [
        match.group(1) or match.group(2)
        for line in seed.splitlines()
        if (
            match := re.fullmatch(
                r"(CONFIG_[^= ]+)=.*|# (CONFIG_[^ ]+) is not set", line
            )
        )
    ]


def test_a_later_seed_replaces_an_earlier_line(tmp_path: Path) -> None:
    # The later seed's line stands where it stands; comments stay.
    (tmp_path / "a.seed").write_text(
        '# a\nCONFIG_A=y\n# CONFIG_B is not set\nCONFIG_C="-O2"\nCONFIG_D=m\n',
        encoding="utf-8",
    )
    (tmp_path / "b.seed").write_text(
        '# b\nCONFIG_B=y\nCONFIG_C="-O3"\n', encoding="utf-8"
    )
    result = awk_program("merge-seeds.awk", "a.seed", "b.seed", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert (
        result.stdout
        == '# a\nCONFIG_A=y\nCONFIG_D=m\n# b\nCONFIG_B=y\nCONFIG_C="-O3"\n'
    )


def test_a_seed_appends_to_a_string_option(tmp_path: Path) -> None:
    # The appended text joins the value so far, where the append stands.
    (tmp_path / "a.seed").write_text(
        'CONFIG_C="-O2 -pipe"\nCONFIG_D=m\n', encoding="utf-8"
    )
    (tmp_path / "b.seed").write_text(
        '# b\nCONFIG_C+=" -fsanitize=undefined"\n', encoding="utf-8"
    )
    result = awk_program("merge-seeds.awk", "a.seed", "b.seed", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert (
        result.stdout == 'CONFIG_D=m\n# b\nCONFIG_C="-O2 -pipe -fsanitize=undefined"\n'
    )


def test_a_name_with_a_plus_is_no_append(tmp_path: Path) -> None:
    (tmp_path / "a.seed").write_text(
        "# CONFIG_PACKAGE_g++ is not set\n", encoding="utf-8"
    )
    (tmp_path / "b.seed").write_text("CONFIG_PACKAGE_g++=y\n", encoding="utf-8")
    result = awk_program("merge-seeds.awk", "a.seed", "b.seed", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "CONFIG_PACKAGE_g++=y\n"


@pytest.mark.parametrize("earlier", ["", "CONFIG_C=y\n", "# CONFIG_C is not set\n"])
def test_an_append_to_no_string_value_fails(earlier: str, tmp_path: Path) -> None:
    (tmp_path / "a.seed").write_text(earlier, encoding="utf-8")
    (tmp_path / "b.seed").write_text('CONFIG_C+=" -O3"\n', encoding="utf-8")
    result = awk_program("merge-seeds.awk", "a.seed", "b.seed", cwd=tmp_path)
    assert result.returncode != 0
    assert "CONFIG_C appends to no string value" in result.stderr


def test_the_ubsan_profile_sanitizes_the_toolchain_s_flags(tmp_path: Path) -> None:
    def optimization(profile: str) -> str:
        composed = _compose(profile, "r4s", tmp_path)
        found = re.search(
            r'^CONFIG_TARGET_OPTIMIZATION="(.*)"$', composed, re.MULTILINE
        )
        assert found is not None, profile
        return str(found[1])

    sanitizers = " -fsanitize=undefined -fsanitize-trap=undefined"
    assert optimization("ubsan") == optimization("ci") + sanitizers


@pytest.mark.parametrize("profile", PROFILES)
def test_a_composed_seed_holds_one_line_per_option(
    profile: str, tmp_path: Path
) -> None:
    # configure_tree checks every line of it against the configuration,
    # which can hold only one value per option.
    for board in ("", *(board.id for board in load_all())):
        options = _options(_compose(profile, board, tmp_path))
        assert len(options) == len(set(options)), (profile, board)


def test_board_only_seeds_leave_the_toolchain_alone(tmp_path: Path) -> None:
    # The toolchain is built from the board-neutral composition, which
    # its key hashes: the ubsan profile's is the ci profile's, so is its
    # toolchain, which a weekly ubsan run takes from main's.
    assert _compose("ubsan", "", tmp_path) == _compose("ci", "", tmp_path)


def test_board_only_seeds_build_apart(tmp_path: Path) -> None:
    # The board's -mcpu still comes last, after the ubsan seed's flags,
    # and the build has directories of its own.
    seed = _compose("ubsan", "r4s", tmp_path).splitlines()
    assert (
        'CONFIG_EXTRA_OPTIMIZATION="-fno-caller-saves -fno-plt -O3 -mcpu='
        in "\n".join(seed)
    )
    assert 'CONFIG_BUILD_SUFFIX="r4s_ubsan"' in seed
    assert f'CONFIG_BINARY_FOLDER="{tmp_path / "openwrt"}/bin/r4s_ubsan"' in seed
    assert 'CONFIG_BUILD_SUFFIX="r4s"' in _compose("dev", "r4s", tmp_path).splitlines()
