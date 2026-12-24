"""What the toolchain's functions read (scripts/lib/toolchain.sh)."""

from typing import TYPE_CHECKING

from orbyt_tests.model.shell import library

if TYPE_CHECKING:
    from pathlib import Path


def test_toolchain_stages_name_what_only_toolchain_build_builds(tmp_path: Path) -> None:
    # A board's time log: what tools/, toolchain/ or Go's host toolchain
    # ran is named once per stage; the board's own packages are not.
    # Host builds name their stages host-* (patch 0042).
    log = tmp_path / "build-time-r4s.tsv"
    log.write_text(
        "".join(
            f"{time}\t{event}\t{stage}\t{name}\n"
            for time, event, stage, name in (
                (1, "begin", "host-prepare", "tools/flock"),
                (2, "end", "host-prepare", "tools/flock"),
                (3, "begin", "host-compile", "tools/rust"),
                (4, "begin", "host-compile", "toolchain/gcc/final"),
                (5, "begin", "host-compile", "package/feeds/packages/golang1.27"),
                (6, "begin", "host-compile", "package/feeds/packages/golang1.27"),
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
        "toolchain/gcc/final [host-compile]",
        "tools/flock [host-prepare]",
        "tools/rust [host-compile]",
    ]
