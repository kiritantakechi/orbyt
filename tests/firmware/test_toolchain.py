"""firmware/toolchain: optimization is configured, not patched in.

Optimization comes from configuration, not from build system patches.
C, Rust and Go packages are compiled for the board alike, and every
program and library of the image packs its relative relocations. Every
package is hardened, and no program of the image is linked at a fixed
address.
"""

import re
from fnmatch import fnmatch
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.elf import (
    IDENT,
    has_text_relocations,
    is_position_dependent,
    relocations,
)
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.sandbox.oci import extract_root

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from pathlib import Path

    from orbyt_tests.model.boards import Board
    from orbyt_tests.model.outputs import Manifest

CAPABILITY = "firmware/toolchain"
PATCHES = REPO_DIR / "patches" / "openwrt"
OPTIMIZATION = re.compile(r"-O([0-3gsz]|fast)?")
MCPU = re.compile(r"-mcpu=.+")
# The options that relax IEEE floating-point semantics (toolchain-o3
# D2).
RELAXING = frozenset(
    {
        "-Ofast",
        "-ffast-math",
        "-funsafe-math-optimizations",
        "-ffinite-math-only",
        "-fno-signed-zeros",
        "-fno-trapping-math",
        "-fassociative-math",
    }
)
# The Arm architecture level of each of the boards' cores, as GOARM64
# names it (package-tuning D4).
ARM_LEVELS = frozendict(
    {
        "cortex-a53": "v8.0",
        "cortex-a72": "v8.0",
        "cortex-a55": "v8.2",
        "cortex-a76": "v8.2",
    }
)
NO_INTERPOSITION = "-fno-semantic-interposition"
# GCC's C++ library, which the toolchain's own build links, without the
# packages' link flags (package-tuning D3).
TOOLCHAIN_LIBRARY = "usr/lib/libstdc++.so.*"
# The flags each hardening option of a package's build gives
# (hardening-baseline D2), and the families of which GCC takes the last.
STACK_PROTECTOR = re.compile(r"-f(no-)?stack-protector(-.+)?")
POSITION_INDEPENDENT = re.compile(r"-f(no-)?(pic|PIC|pie|PIE)")
FORTIFY = re.compile(r"-[DU]_FORTIFY_SOURCE(=.*)?")
FULL_RELRO = ("-Wl,-z,now", "-Wl,-z,relro")
# The first fortify-headers to implement _FORTIFY_SOURCE=3 (openwrt
# patch 0066).
FORTIFY_LEVEL_3 = 3


def _last(flags: Sequence[str], pattern: re.Pattern[str]) -> int:
    """Return the index of the last of ``flags`` matching ``pattern``.

    GCC takes that one.
    """
    return max(i for i, flag in enumerate(flags) if pattern.fullmatch(flag))


def _cores(board: Board) -> tuple[str, ...]:
    """Return the cores the board's -mcpu names, big before LITTLE."""
    return tuple(board.cpu.partition("+")[0].split("."))


def _elf_files(root: Path) -> Iterator[tuple[str, bytes]]:
    """Yield each 64-bit ELF file under ``root``, by its path there."""
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            content = path.read_bytes()
            if content.startswith(IDENT):
                yield path.relative_to(root).as_posix(), content


@pytest.fixture(scope="module")
def image_root(emulation_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Return the image's root filesystem, extracted once."""
    output = tmp_path_factory.mktemp("image") / "root"
    return extract_root(emulation_dir / "disk.raw", output)


@spec(CAPABILITY, "Optimization through configuration only", "Audit patch queue")
def test_patch_queue_leaves_target_mk_alone() -> None:
    changed = {
        line.split()[3].removeprefix("b/")
        for patch in PATCHES.glob("*.patch")
        for line in patch.read_text(encoding="utf-8").splitlines()
        if line.startswith("diff --git ")
    }
    assert changed
    assert "include/target.mk" not in changed


@spec(CAPABILITY, "Optimization flags for big.LITTLE cores", "Check compile command")
def test_packages_compile_for_the_board(board: Board, manifest: Manifest) -> None:
    # Every target package compiles with TARGET_CFLAGS, which the
    # manifest records.
    flags = manifest.cflags
    size = flags.index("-Os")
    optimization = _last(flags, OPTIMIZATION)
    cpu = _last(flags, MCPU)
    assert flags[optimization] == "-O3"
    assert flags[cpu] == f"-mcpu={board.cpu}"
    assert size < optimization
    assert size < cpu


@spec(
    CAPABILITY, "Kernel at its supported optimization level", "Check the kernel's flags"
)
def test_the_kernel_compiles_for_the_board(board: Board, manifest: Manifest) -> None:
    # Kbuild appends the flags the build adds (KCFLAGS) after its own.
    flags = manifest.kernel_cflags
    assert flags[_last(flags, OPTIMIZATION)] == "-O2"
    assert flags[_last(flags, MCPU)] == f"-mcpu={board.cpu}"


@spec(
    CAPABILITY,
    "No relaxed floating-point semantics",
    "Check for relaxed floating point",
)
@pytest.mark.parametrize("key", ["cflags", "package_cflags", "kernel_cflags"])
def test_no_flag_relaxes_floating_point(key: str, manifest: Manifest) -> None:
    assert not RELAXING & set(getattr(manifest, key))


@spec(
    CAPABILITY,
    "Rust packages compiled as the C packages",
    "Check a Rust package's flags",
)
def test_rust_packages_compile_for_the_board(board: Board, manifest: Manifest) -> None:
    # At the C packages' level, for the LITTLE core, which LLVM names.
    flags = manifest.rustflags
    assert flags is not None
    optimization = manifest.cflags[_last(manifest.cflags, OPTIMIZATION)]
    assert manifest.rust_opt_level == optimization.removeprefix("-O")
    cpus = [flag for flag in flags if flag.startswith("-Ctarget-cpu=")]
    assert cpus == [f"-Ctarget-cpu={_cores(board)[-1]}"]


@spec(CAPABILITY, "Go packages for the board's cores", "Check a Go package's level")
def test_go_packages_compile_for_the_board(board: Board, manifest: Manifest) -> None:
    assert manifest.goarm64 == min(ARM_LEVELS[core] for core in _cores(board))


@spec(
    CAPABILITY,
    "Calls within a shared library bound at build time",
    "Check a package's flags",
)
def test_packages_bind_their_own_calls(manifest: Manifest) -> None:
    assert manifest.package_cflags is not None
    assert NO_INTERPOSITION in manifest.package_cflags


@spec(
    CAPABILITY,
    "Calls within a shared library bound at build time",
    "Check the toolchain's and the kernel's flags",
)
def test_the_toolchain_and_the_kernel_keep_interposition(manifest: Manifest) -> None:
    assert NO_INTERPOSITION not in manifest.toolchain_cflags
    assert NO_INTERPOSITION not in manifest.kernel_cflags


@spec(CAPABILITY, "Packed relative relocations", "Read the image's dynamic objects")
def test_dynamic_objects_pack_their_relative_relocations(image_root: Path) -> None:
    unpacked = [
        name
        for name, elf in _elf_files(image_root)
        if relocations(elf).unpacked and not fnmatch(name, TOOLCHAIN_LIBRARY)
    ]
    assert unpacked == []


@spec(CAPABILITY, "Hardened packages", "Check a package's hardening flags")
def test_packages_are_hardened(manifest: Manifest) -> None:
    flags = manifest.package_cflags
    assert flags is not None
    assert flags[_last(flags, STACK_PROTECTOR)] == "-fstack-protector-strong"
    assert flags[_last(flags, POSITION_INDEPENDENT)] == "-fPIC"
    assert flags[_last(flags, FORTIFY)] == "-D_FORTIFY_SOURCE=3"
    assert set(FULL_RELRO) <= set(flags)


@spec(CAPABILITY, "Hardened packages", "Check the toolchain's fortify headers")
def test_fortify_headers_implement_level_3(manifest: Manifest) -> None:
    assert manifest.fortify_headers is not None
    major = int(manifest.fortify_headers.split(".")[0])
    assert major >= FORTIFY_LEVEL_3, manifest.fortify_headers


@spec(CAPABILITY, "Hardened packages", "Read the image's programs")
def test_no_program_at_a_fixed_address(image_root: Path) -> None:
    fixed = [name for name, elf in _elf_files(image_root) if is_position_dependent(elf)]
    assert fixed == []


@spec(CAPABILITY, "Hardened packages", "Read the image's dynamic entries")
def test_no_file_relocates_its_code(image_root: Path) -> None:
    relocated = [
        name for name, elf in _elf_files(image_root) if has_text_relocations(elf)
    ]
    assert relocated == []
