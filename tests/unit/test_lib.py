"""The shell library's modules (scripts/lib/)."""

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
import yaml

from orbyt_tests.model import git, process
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.shell import CORE, awk_program, library

if TYPE_CHECKING:
    import subprocess

WORKFLOW = REPO_DIR / ".github" / "workflows" / "build.yml"
PROFILES = tuple(
    line.split(":")[0]
    for line in (REPO_DIR / "config" / "profiles")
    .read_text(encoding="utf-8")
    .splitlines()
    if line and not line.startswith("#")
)


def _missing_lines(tmp_path: Path, wanted: str, actual: str) -> list[str]:
    """Return what missing_config_lines finds missing from ``actual``.

    It looks for the lines of ``wanted``.
    """
    (tmp_path / "wanted").write_text(wanted, encoding="utf-8")
    (tmp_path / "actual").write_text(actual, encoding="utf-8")
    result = library(
        "tree", 'missing_config_lines "$1" "$2"', "wanted", "actual", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    return [line.strip() for line in result.stdout.splitlines()]


def test_every_seed_line_is_checked(tmp_path: Path) -> None:
    # Packages' symbols hold "-", "." and "+": each such line the
    # configuration lacks, or holds with another value, is named like
    # any other.
    wanted = """\
# The seed's comments are no options.
CONFIG_TARGET_rockchip=y
# CONFIG_PACKAGE_openwrt-keyring is not set
CONFIG_PACKAGE_kmod-nf-conntrack6=m
CONFIG_PACKAGE_libstdcpp6.x+=y
CONFIG_PACKAGE_orbyt-keyring=y
"""
    actual = """\
CONFIG_TARGET_rockchip=y
CONFIG_PACKAGE_openwrt-keyring=y
CONFIG_PACKAGE_orbyt-keyring=y
"""
    assert _missing_lines(tmp_path, wanted, actual) == [
        "# CONFIG_PACKAGE_openwrt-keyring is not set",
        "CONFIG_PACKAGE_kmod-nf-conntrack6=m",
        "CONFIG_PACKAGE_libstdcpp6.x+=y",
    ]


# An output directory's apks, and whether each is stale: of packages the
# configuration builds, with and without an ABI version and a release,
# a library's whose name ends in a digit, its ABI version after a dash;
# the kernel's, which is in neither file; and two left by earlier
# builds, a kmod no longer selected and a library under its earlier ABI
# version.
APKS = frozendict(
    {
        "targets/packages/kernel-6.18.55~6fcccb57-r1.apk": False,
        "targets/packages/kmod-dummy-6.18.55-r1.apk": False,
        "targets/packages/kmod-gone-6.18.52-r1.apk": True,
        "packages/base/libjson-c5-0.19-r3.apk": False,
        "packages/base/libjson-c4-0.18-r1.apk": True,
        "packages/base/libsqlite3-0-3.50.4-r1.apk": False,
        "packages/base/resolveip-2.apk": False,
        "packages/luci/luci-i18n-base-zh-cn-26.297.60563~4bfd110.apk": False,
    }
)
SELECTED = """\
CONFIG_PACKAGE_kmod-dummy=m
# CONFIG_PACKAGE_kmod-gone is not set
CONFIG_PACKAGE_libjson-c=y
CONFIG_PACKAGE_libsqlite3=y
CONFIG_PACKAGE_luci-i18n-base-zh-cn=y
CONFIG_PACKAGE_resolveip=y
"""
PACKAGEINFO = """\
Source-Makefile: package/kernel/linux/Makefile

Package: kmod-dummy
Version: <LINUX_VERSION>-r
@@

Package: kmod-gone
Version: <LINUX_VERSION>-r
@@

Source-Makefile: package/libs/libjson-c/Makefile

Package: libjson-c
Version: 0.19-r3
ABI-Version: 5
@@

Source-Makefile: feeds/packages/libs/sqlite3/Makefile

Package: libsqlite3
Version: 3.50.4-r1
ABI-Version: 0
@@

Source-Makefile: package/network/utils/resolveip/Makefile

Package: resolveip
Version: 2
@@

Source-Makefile: feeds/luci/modules/luci-base/Makefile

Package: luci-i18n-base-zh-cn
Version: 26.297.60563~4bfd110
@@
"""


def _stale(tmp_path: Path, apks: list[str]) -> subprocess.CompletedProcess[str]:
    """Return what stale_packages finds among ``apks``.

    The output directory is under ``tmp_path``.
    """
    (tmp_path / "config").write_text(SELECTED, encoding="utf-8")
    (tmp_path / "packageinfo").write_text(PACKAGEINFO, encoding="utf-8")
    for apk in apks:
        (tmp_path / "bin" / apk).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "bin" / apk).touch()
    return library(
        "tree", 'stale_packages "$@"', "bin", "config", "packageinfo", cwd=tmp_path
    )


def test_the_packages_the_configuration_no_longer_builds_are_stale(
    tmp_path: Path,
) -> None:
    result = _stale(tmp_path, list(APKS))
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == sorted(
        f"bin/{apk}" for apk, stale in APKS.items() if stale
    )


def test_an_apk_without_a_version_fails(tmp_path: Path) -> None:
    result = _stale(tmp_path, ["packages/base/odd.apk"])
    assert result.returncode != 0
    assert "cannot tell the package of bin/packages/base/odd.apk" in result.stderr


def test_an_output_directory_not_made_yet_holds_no_stale_package(
    tmp_path: Path,
) -> None:
    result = library(
        "tree", 'stale_packages "$@"', "bin", "config", "packageinfo", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def _failed_builds(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """Return what failed_builds says of the logs under ``tmp_path``."""
    return library("tree", 'failed_builds "$@"', "logs", cwd=tmp_path)


def _log(tmp_path: Path, name: str, lines: int) -> None:
    """Write a build log of ``lines`` numbered lines under logs/."""
    log = tmp_path / "logs" / name
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        "".join(f"{name} {n}\n" for n in range(1, lines + 1)), encoding="utf-8"
    )


def test_a_failed_build_shows_the_end_of_its_logs(tmp_path: Path) -> None:
    failed = "package/feeds/orbyt/dashboard"
    variant = "package/feeds/orbyt/proxy"
    _log(tmp_path, f"{failed}/compile.txt", 60)
    _log(tmp_path, f"{failed}/check-compile.txt", 3)
    _log(tmp_path, f"{variant}/full/compile.txt", 2)
    _log(tmp_path, "package/feeds/orbyt/built/compile.txt", 2)
    (tmp_path / "logs" / "package" / "error.txt").write_text(
        f"    ERROR: {failed} failed to build.\n"
        f"    ERROR: {variant} failed to build (build variant: full).\n"
        f"    ERROR: {failed} failed to build.\n",
        encoding="utf-8",
    )
    result = _failed_builds(tmp_path)
    assert result.returncode == 0, result.stderr
    shown = result.stderr.splitlines()
    assert shown[0] == f"==> the end of {failed}/compile.txt"
    assert shown[1:51] == [f"  {failed}/compile.txt {n}" for n in range(11, 61)]
    assert shown[51:] == [
        f"==> the end of {variant}/full/compile.txt",
        *(f"  {variant}/full/compile.txt {n}" for n in (1, 2)),
    ]


def test_a_build_that_failed_nothing_shows_no_log(tmp_path: Path) -> None:
    _log(tmp_path, "package/feeds/orbyt/built/compile.txt", 2)
    result = _failed_builds(tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def _environment(**env: str) -> dict[str, str]:
    """Return this process's environment, without a work directory.

    ``env`` is added to it.
    """
    environment = {
        name: value for name, value in os.environ.items() if name != "ORBYT_WORKDIR"
    }
    return {**environment, **env}


def test_trim_keeps_what_the_build_used(tmp_path: Path) -> None:
    # The caches refresh an entry's time when they use it: sccache on
    # every hit, Go only an entry more than an hour old. What a build
    # begun at `start` used is newer than `start` in sccache's cache,
    # and than the hour before it in Go's.
    start = 1_700_000_000
    tree = tmp_path / "openwrt"
    entries = {
        "tmp/go-build/aa/used": start - 1800,
        "tmp/go-build/aa/unused": start - 3600,
        "tmp/go-build/bb/new": start + 60,
        ".sccache/a/used": start + 60,
        ".sccache/a/unused": start,
    }
    for name, mtime in entries.items():
        entry = tree / name
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(name, encoding="utf-8")
        os.utime(entry, (mtime, mtime))
    (tree / ".config").touch()

    def kept(**env: str) -> set[str]:
        trim = 'compiler_cache_trim "$1" "$2"'
        result = library("cache", trim, str(tree), str(start), env=_environment(**env))
        assert result.returncode == 0, result.stderr
        return {
            path.relative_to(tree).as_posix()
            for path in tree.rglob("*")
            if path.is_file()
        }

    # Only CI asks for it.
    assert kept() == {".config", *entries}
    assert kept(ORBYT_COMPILER_CACHE_TRIM="1") == {
        ".config",
        "tmp/go-build/aa/used",
        "tmp/go-build/bb/new",
        ".sccache/a/used",
    }


def _rust_std(tree: Path) -> str:
    """Return what toolchain_rust_std makes of the Rust libraries.

    The libraries are those in ``tree``.
    """
    result = library("toolchain", 'toolchain_rust_std "$1"', str(tree))
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_an_uninstalled_rust_has_no_standard_library(tmp_path: Path) -> None:
    # Rust's uninstaller removes the libraries and leaves their
    # directories.
    target = "aarch64-unknown-linux-musl"
    lib = tmp_path / "staging_dir" / "hostpkg" / "lib" / "rustlib" / target / "lib"
    lib.mkdir(parents=True)
    assert _rust_std(tmp_path) == ""
    (lib / "libstd.rlib").write_bytes(b"std")
    listing = f"{hashlib.sha256(b'std').hexdigest()}  ./{target}/lib/libstd.rlib\n"
    assert _rust_std(tmp_path) == hashlib.sha256(listing.encode()).hexdigest()


def test_toolchain_stages_name_what_only_toolchain_build_builds(tmp_path: Path) -> None:
    # A board's time log: what tools/, toolchain/ or the Go and Rust
    # host toolchains ran is named once per stage; the board's own
    # packages are not. Host builds name their stages host-* (patch
    # 0042).
    log = tmp_path / "build-time-r4s.tsv"
    log.write_text(
        "".join(
            f"{time}\t{event}\t{stage}\t{name}\n"
            for time, event, stage, name in (
                (1, "begin", "host-prepare", "tools/flock"),
                (2, "end", "host-prepare", "tools/flock"),
                (3, "begin", "host-compile", "toolchain/gcc/final"),
                (4, "begin", "host-compile", "package/feeds/packages/golang1.27"),
                (5, "begin", "host-compile", "package/feeds/packages/rust"),
                (6, "begin", "host-compile", "package/feeds/packages/rust"),
                (7, "begin", "compile", "package/feeds/orbyt/honk"),
                (8, "begin", "compile", "package/feeds/packages/golang-protobuf"),
                (9, "begin", "compile", "package/feeds/orbyt/einat"),
                (10, "begin", "compile", "target/linux"),
            )
        ),
        encoding="utf-8",
    )
    result = library("toolchain", 'toolchain_stages "$1"', str(log))
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "package/feeds/packages/golang1.27 [host-compile]",
        "package/feeds/packages/rust [host-compile]",
        "toolchain/gcc/final [host-compile]",
        "tools/flock [host-prepare]",
    ]


def _tree(command: str, *args: str) -> None:
    """Run ``command`` with the tree module loaded.

    Its arguments are ``args``.
    """
    result = library("tree", command, *args)
    assert result.returncode == 0, result.stderr


OLD = 1_700_000_000


def test_an_unchanged_link_keeps_its_time(tmp_path: Path) -> None:
    link = tmp_path / "link"
    _tree('symlink "$1" "$2"', "target", str(link))
    os.utime(link, (OLD, OLD), follow_symlinks=False)
    _tree('symlink "$1" "$2"', "target", str(link))
    assert link.lstat().st_mtime == OLD
    _tree('symlink "$1" "$2"', "other", str(link))
    assert link.readlink() == Path("other")


def test_an_unchanged_file_keeps_its_time(tmp_path: Path) -> None:
    file = tmp_path / "file"
    file.write_text("same\n", encoding="utf-8")
    os.utime(file, (OLD, OLD))
    _tree('printf "same\\n" | update_file "$1"', str(file))
    assert file.stat().st_mtime == OLD
    _tree('printf "other\\n" | update_file "$1"', str(file))
    assert file.read_text(encoding="utf-8") == "other\n"
    assert file.stat().st_mtime > OLD
    assert sorted(path.name for path in tmp_path.iterdir()) == ["file"]


def test_an_unchanged_configuration_keeps_its_time(tmp_path: Path) -> None:
    # A stand-in tree whose defconfig keeps the seed as the
    # configuration.
    tree = tmp_path / "openwrt"
    (tree / "tmp").mkdir(parents=True)
    (tree / "Makefile").write_text("defconfig:\n\t@:\n", encoding="utf-8")
    config = tree / ".config"
    seed = tmp_path / "seed"

    def configure(text: str) -> float:
        seed.write_text(text, encoding="utf-8")
        _tree('configure_tree "$1" "$2"', str(tree), str(seed))
        return config.stat().st_mtime

    board = 'CONFIG_BUILD_SUFFIX="r4s"\nCONFIG_X=y\n'
    configure(board)
    # The build directories were configured with it long ago.
    for path in (config, tree / "tmp" / "orbyt-config-r4s"):
        os.utime(path, (OLD, OLD))
    assert configure("CONFIG_X=y\n") > OLD
    assert configure(board) == OLD
    assert configure(board.replace("=y", "=n")) > OLD
    assert configure(board) > OLD


def test_go_cache_counts_what_go_compiled(tmp_path: Path) -> None:
    # Go writes an action entry, its creation time inside, only for an
    # action it ran; a hit refreshes an old entry's file time alone.
    start = 1_700_000_000
    tree = tmp_path / "openwrt"
    cache = tree / "tmp" / "go-build"
    entries = (
        ("aa", "11", 10, start - 86_400, b"compiled"),  # a hit
        ("bb", "22", 10, start + 60, b"compiled"),  # compiled anew
        ("cc", "e3", 0, start + 60, None),  # an action with no output
        ("dd", "44", 514, start + 60, b"go index v2 ..."),  # sources unpacked anew
    )
    for action, output, size, created, data in entries:
        action_id, output_id = action * 32, output * 32
        entry = cache / action / f"{action_id}-a"
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(
            f"v1 {action_id} {output_id} {size:20d} {created * 10**9:20d}\n",
            encoding="utf-8",
        )
        if data is not None:
            (cache / output).mkdir(exist_ok=True)
            (cache / output / f"{output_id}-d").write_bytes(data)
    for path in cache.rglob("*-[ad]"):
        os.utime(path, (start + 120, start + 120))
    result = library("cache", 'go_cache_compiled "$1" "$2"', str(tree), str(start))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1"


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


def _paths(event: str) -> list[str]:
    """Return build.yml's paths for an event.

    Its key ``on`` is read by YAML 1.1 as true.
    """
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return cast("list[str]", workflow[True][event]["paths"])


def _github_glob(pattern: str) -> re.Pattern[str]:
    """Return a GitHub filter pattern's regular expression.

    ``**`` crosses slashes, ``*`` does not.
    """
    parts = re.split(r"(\*\*/|\*\*|\*)", pattern)
    wildcards = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}
    return re.compile("".join(wildcards.get(part, re.escape(part)) for part in parts))


def _github_reads(patterns: list[str], path: str) -> bool:
    """Return whether GitHub runs a workflow for a change to ``path``.

    The workflow is filtered by ``patterns``.
    """
    runs = False
    for pattern in patterns:
        negated = pattern.startswith("!")
        if _github_glob(pattern.removeprefix("!")).fullmatch(path):
            runs = not negated
    return runs


def test_the_library_reads_the_workflow_s_paths() -> None:
    result = library("runs", "build_paths")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == _paths("push") == _paths("pull_request")


# Paths in and out of each pattern of the workflow's list.
SAMPLE_PATHS = (
    "scripts/build.sh",
    "tests/build/test_ci.py",
    "upstream.lock",
    "openspec/specs/build/ci/spec.md",
    "openspec/config.yaml",
    "docs/ci.md",
    "docs/patches.md",
    "docs/services.md",
    "docs/old/patches.md",
    "README.md",
    "feed/utils/orbyt-ab/README.md",
    "docsite/index.html",
    "openspec.lock",
)


def test_build_reads_answers_as_github_does() -> None:
    patterns = _paths("push")
    script = (
        'for path in "$@"; do if build_reads "$path"; then echo yes;'
        " else echo no; fi; done"
    )
    result = library("runs", script, *SAMPLE_PATHS)
    assert result.returncode == 0, result.stderr
    answers = dict(zip(SAMPLE_PATHS, result.stdout.split(), strict=True))
    assert answers == {
        path: "yes" if _github_reads(patterns, path) else "no" for path in SAMPLE_PATHS
    }
    assert {path for path, answer in answers.items() if answer == "no"} == {
        "openspec/specs/build/ci/spec.md",
        "openspec/config.yaml",
        "docs/ci.md",
        "docs/old/patches.md",
        "README.md",
        "feed/utils/orbyt-ab/README.md",
    }


def _repository_of(clone: Path, **env: str) -> subprocess.CompletedProcess[str]:
    """Run github_repository on ``clone``, as outside CI."""
    environment = {
        name: value for name, value in os.environ.items() if name != "GITHUB_REPOSITORY"
    }
    return library(
        "github", 'github_repository "$1"', str(clone), env={**environment, **env}
    )


def test_the_github_repository_is_the_clone_s_own(tmp_path: Path) -> None:
    clone = tmp_path / "clone"
    clone.mkdir()
    git.run(clone, "init", "-q")
    # A clone with no remote on GitHub names none.
    git.run(
        clone, "remote", "add", "codeberg", "https://codeberg.org/someone/orbyt.git"
    )
    without = _repository_of(clone)
    assert without.returncode != 0
    assert "GITHUB_REPOSITORY" in without.stderr
    # A fork's clone names the fork, by either form of URL.
    git.run(clone, "remote", "add", "origin", "https://github.com/someone/fork.git")
    assert _repository_of(clone).stdout.strip() == "someone/fork"
    git.run(clone, "remote", "set-url", "origin", "git@github.com:someone/fork")
    assert _repository_of(clone).stdout.strip() == "someone/fork"
    # CI says which.
    assert _repository_of(clone, GITHUB_REPOSITORY="ci/run").stdout.strip() == "ci/run"


def test_a_scratch_directory_goes_with_its_shell(tmp_path: Path) -> None:
    # The directory is made in $TMPDIR, the command runs before it goes,
    # and an interrupt ends the shell rather than leaving it to go on
    # without its directory.
    command = (
        'scratch_dir orbyt-test "echo left > $1/left"; echo "${scratch}"; '
        'touch "${scratch}/file"; kill -INT $$; echo "went on"'
    )
    result = library("", command, str(tmp_path), env=_environment(TMPDIR=str(tmp_path)))
    assert result.returncode == 130, result.stderr
    scratch = Path(result.stdout.splitlines()[0])
    assert scratch.parent == tmp_path
    assert scratch.name.startswith("orbyt-test.")
    assert not scratch.exists()
    assert "went on" not in result.stdout
    assert (tmp_path / "left").read_text(encoding="utf-8") == "left\n"


def test_a_scratch_directory_is_on_the_work_volume(tmp_path: Path) -> None:
    # The VM's /tmp is memory: with a work directory, its tmp/ holds the
    # files, and a subshell's directory is its own.
    workdir = tmp_path / "work"
    workdir.mkdir()
    command = (
        'scratch_dir outer; ( scratch_dir inner; echo "${scratch}" ); '
        '[ -d "${scratch}" ] && echo "${scratch}"'
    )
    result = library("", command, env=_environment(ORBYT_WORKDIR=str(workdir)))
    assert result.returncode == 0, result.stderr
    inner, outer = (Path(line) for line in result.stdout.splitlines())
    assert inner.parent == outer.parent == workdir / "tmp"
    assert not inner.exists()
    assert not outer.exists()


def test_the_manifest_lists_its_directory_s_files(tmp_path: Path) -> None:
    # Every file but the manifest itself, or the files a list names.
    build = tmp_path / "build"
    (build / "targets").mkdir(parents=True)
    (build / "targets" / "image.img.gz").write_bytes(b"image")
    (build / "diffconfig").write_bytes(b"config")
    (build / "manifest.json").write_text("{}", encoding="utf-8")

    def sha256(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    result = library(
        "manifest",
        'echo \'{"board": "r4s"}\' | manifest_write "$1"',
        str(build),
    )
    assert result.returncode == 0, result.stderr
    assert json.loads((build / "manifest.json").read_text(encoding="utf-8")) == {
        "board": "r4s",
        "files": {
            "diffconfig": sha256(b"config"),
            "targets/image.img.gz": sha256(b"image"),
        },
    }
    (tmp_path / "list").write_text("targets/image.img.gz\n", encoding="utf-8")
    result = library(
        "manifest",
        'manifest_write "$1" "$2" <"$1/manifest.json"',
        str(build),
        str(tmp_path / "list"),
    )
    assert result.returncode == 0, result.stderr
    assert json.loads((build / "manifest.json").read_text(encoding="utf-8")) == {
        "board": "r4s",
        "files": {"targets/image.img.gz": sha256(b"image")},
    }


def test_a_release_s_manifest_is_written_whole(tmp_path: Path) -> None:
    # A manifest that lists every package of a ci build, rewritten for
    # the files signed: past what one argument of a command may hold.
    build = tmp_path / "build"
    build.mkdir()
    (build / "image.img.gz").write_bytes(b"image")
    listed = {f"packages/package-{number}.apk": "0" * 64 for number in range(40000)}
    (tmp_path / "manifest.json").write_text(
        json.dumps({"files": listed}), encoding="utf-8"
    )
    (tmp_path / "list").write_text("image.img.gz\n", encoding="utf-8")
    result = library(
        "manifest",
        'manifest_write "$1" "$2" <"$3"',
        str(build),
        str(tmp_path / "list"),
        str(tmp_path / "manifest.json"),
    )
    assert result.returncode == 0, result.stderr
    assert json.loads((build / "manifest.json").read_text(encoding="utf-8")) == {
        "files": {"image.img.gz": hashlib.sha256(b"image").hexdigest()}
    }


def test_a_name_sha256sum_escapes_is_not_listed(tmp_path: Path) -> None:
    build = tmp_path / "build"
    build.mkdir()
    (build / "a\\b").write_bytes(b"file")
    result = library("manifest", 'echo "{}" | manifest_write "$1"', str(build))
    assert result.returncode != 0
    assert "backslash" in result.stderr
    assert not (build / "manifest.json").exists()


def test_a_fact_the_build_did_not_leave_fails(tmp_path: Path) -> None:
    fact = tmp_path / "kernel.version"
    read = 'manifest_fact "$1" "kernel version"'
    for contents in (None, ""):
        if contents is not None:
            fact.write_text(contents, encoding="utf-8")
        result = library("manifest", read, str(fact))
        assert result.returncode != 0, contents
        assert f"the build left no kernel version in {fact}" in result.stderr
    fact.write_text("6.18.60~hash-r1", encoding="utf-8")
    result = library("manifest", read, str(fact))
    assert (result.returncode, result.stdout) == (0, "6.18.60~hash-r1")


def test_flags_are_recorded_one_space_apart_without_the_build_s_paths() -> None:
    flags = "-O3  -fmacro-prefix-map=/work/build_dir/ucode=ucode\n-flto=auto "
    result = library("manifest", 'printf %s "$1" | manifest_flags', flags)
    assert (result.returncode, result.stdout) == (0, "-O3 -flto=auto\n")


def test_a_makefile_value_is_its_directory_s(tmp_path: Path) -> None:
    package = tmp_path / "package" / "ucode"
    package.mkdir(parents=True)
    (package / "Makefile").write_text(
        "TARGET_CFLAGS = -O3 -mcpu=$(notdir $(TOPDIR))\nval.%:\n\t@echo $($*)\n",
        encoding="utf-8",
    )

    def value(variable: str, directory: str) -> subprocess.CompletedProcess[str]:
        command = 'makefile_value "$@"'
        return library("tree", command, str(tmp_path), variable, directory)

    result = value("TARGET_CFLAGS", "package/ucode")
    assert (result.returncode, result.stdout) == (0, f"-O3 -mcpu={tmp_path.name}\n")
    result = value("TARGET_LDFLAGS", "package/ucode")
    assert result.returncode != 0
    assert "package/ucode sets no TARGET_LDFLAGS" in result.stderr
    result = value("TARGET_CFLAGS", "package/honk")
    assert result.returncode != 0
    assert "no makefile in " in result.stderr


def _bin(tmp_path: Path, *tools: str) -> str:
    """Return a PATH of ``tools`` alone, linked into ``tmp_path``."""
    directory = tmp_path / "bin"
    directory.mkdir()
    for tool in tools:
        found = shutil.which(tool)
        assert found is not None, tool
        (directory / tool).symlink_to(found)
    return str(directory)


@pytest.mark.parametrize(
    ("option", "command"),
    [("CONFIG_CCACHE", "ccache_run"), ("CONFIG_RUST_SCCACHE", "sccache_run")],
)
def test_a_selected_compiler_cache_that_is_missing_fails(
    option: str, command: str, tmp_path: Path
) -> None:
    tree = tmp_path / "openwrt"
    tree.mkdir()
    (tree / ".config").write_text("", encoding="utf-8")
    env = _environment(PATH=_bin(tmp_path, "sh", "dirname", "grep"))
    run = f'{command} "$1" --version'
    result = library("cache", run, str(tree), env=env)
    assert (result.returncode, result.stdout) == (0, ""), result.stderr
    (tree / ".config").write_text(f"{option}=y\n", encoding="utf-8")
    result = library("cache", run, str(tree), env=env)
    assert result.returncode != 0
    assert "the configuration selects" in result.stderr


def test_a_first_build_starts_without_its_ccache(tmp_path: Path) -> None:
    # ccache is one of the tree's tools, which its first build builds.
    tree = tmp_path / "openwrt"
    tree.mkdir()
    (tree / ".config").write_text("CONFIG_CCACHE=y\n", encoding="utf-8")
    result = library("cache", 'compiler_cache_start "$1"', str(tree))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().isdigit()


def test_a_script_s_usage_is_its_header_s(tmp_path: Path) -> None:
    script = tmp_path / "scripts" / "image-probe.sh"
    script.parent.mkdir()
    (script.parent / "lib").symlink_to(CORE.parent)
    script.write_text(
        "#!/bin/sh\n"
        "# image-probe: a script that takes a board.\n"
        "# Usage: scripts/image-probe.sh <board> [--deep]   (runs anywhere)\n"
        "set -eu\n"
        '. "$(dirname -- "$0")/lib/core.sh"\n'
        "usage\n",
        encoding="utf-8",
    )
    result = process.result("sh", script)
    assert result.returncode == 1
    assert result.stderr == "error: usage: image-probe <board> [--deep]\n"


def test_a_checksum_is_of_the_standard_input() -> None:
    result = library("", 'printf %s "$1" | sha256', "probe")
    assert result.stdout == f"{hashlib.sha256(b'probe').hexdigest()}\n"


def test_outputs_an_earlier_build_left_are_cleared(tmp_path: Path) -> None:
    # A stand-in tree: its images, a package it still builds and one it
    # no longer does.
    tree = tmp_path / "openwrt"
    images = tree / "bin" / "targets" / "rockchip"
    (tree / "tmp").mkdir(parents=True)
    (tree / "Makefile").write_text(
        "OUTPUT_DIR = $(TOPDIR)/bin\n"
        "BIN_DIR = $(TOPDIR)/bin/targets/rockchip\n"
        "val.%:\n\t@echo $($*)\n",
        encoding="utf-8",
    )
    (tree / ".config").write_text(SELECTED, encoding="utf-8")
    (tree / "tmp" / ".packageinfo").write_text(PACKAGEINFO, encoding="utf-8")
    kept = tree / "bin" / "packages" / "base" / "resolveip-2.apk"
    stale = tree / "bin" / "packages" / "base" / "libjson-c4-0.18-r1.apk"
    kmod = images / "packages" / "kmod-dummy-6.18.55-r1.apk"
    image = images / "factory.img.gz"
    for output in (kept, stale, kmod, image):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.touch()
    result = library("tree", 'clear_outputs "$1"', str(tree))
    assert result.returncode == 0, result.stderr
    left = {path for path in (tree / "bin").rglob("*") if path.is_file()}
    assert left == {kept, kmod}
    assert stale.name in result.stderr


@pytest.mark.parametrize(
    "settings", ["A=1 NAME=value B=2", 'A="1 2" NAME="value" B=2', "NAME=value"]
)
def test_a_setting_is_read_by_its_name(settings: str) -> None:
    read = 'printf "%s\\n" "$1" | manifest_setting NAME'
    result = library("manifest", read, settings)
    assert (result.returncode, result.stdout) == (0, "value\n"), result.stderr


def test_a_setting_that_is_not_there_fails() -> None:
    read = 'printf "%s\\n" "$1" | manifest_setting NAME'
    result = library("manifest", read, "OTHER_NAME=value")
    assert result.returncode != 0
    assert "the build's settings hold no NAME" in result.stderr


def test_a_directory_is_held_to_its_manifest(tmp_path: Path) -> None:
    build = tmp_path / "build"
    build.mkdir()
    (build / "image").write_bytes(b"image")
    (build / "kernel").write_bytes(b"kernel")
    written = library("manifest", 'echo "{}" | manifest_write "$1"', str(build))
    assert written.returncode == 0, written.stderr
    (build / "kernel").write_bytes(b"other")

    def verify(*pattern: str) -> subprocess.CompletedProcess[str]:
        manifest = str(build / "manifest.json")
        return library(
            "manifest", 'manifest_verify "$@"', manifest, str(build), *pattern
        )

    assert verify("^image$").returncode == 0
    result = verify()
    assert result.returncode != 0
    assert f"the files in {build} are not those" in result.stderr


def test_a_directory_s_checksums_list_its_other_files(tmp_path: Path) -> None:
    (tmp_path / "packages").mkdir()
    contents = {"image": b"image", "packages/probe.apk": b"package"}
    for name, data in contents.items():
        (tmp_path / name).write_bytes(data)
    sums = tmp_path / "SHA256SUMS"
    # The second time finds the first's list there.
    for _ in range(2):
        result = library("manifest", 'write_checksums "$1"', str(tmp_path))
        assert result.returncode == 0, result.stderr
        assert sums.read_text(encoding="utf-8") == "".join(
            f"{hashlib.sha256(data).hexdigest()}  {name}\n"
            for name, data in contents.items()
        )


def test_an_audit_names_every_finding_that_does_not_hold() -> None:
    audit = """
        audit_expect "one holds" "one fails" true
        audit_expect "two holds" "two fails" false
        audit_note "three cannot be told"
        audit_fail "four fails"
        audit_end "all hold" "the audit found"
    """
    result = library("audit", audit)
    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "ok    one holds",
        "FAIL  two fails",
        "note  three cannot be told",
        "FAIL  four fails",
    ]
    assert result.stderr.splitlines() == [
        "error: the audit found:",
        "  two fails",
        "  four fails",
    ]


def test_an_audit_whose_findings_hold_passes() -> None:
    audit = 'audit_expect "one holds" "one fails" true; audit_end "all hold" "found"'
    result = library("audit", audit)
    assert (result.returncode, result.stderr) == (0, "==> all hold\n")
