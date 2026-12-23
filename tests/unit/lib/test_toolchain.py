"""What the toolchain's functions read (scripts/lib/toolchain.sh)."""

import hashlib
from typing import TYPE_CHECKING

from orbyt_tests.model.shell import library

if TYPE_CHECKING:
    from pathlib import Path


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
