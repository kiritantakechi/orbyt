"""build/boards: the one toolchain every board's build takes."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.boards import Board, load_all
from orbyt_tests.model.builds import builds_beside, read_manifest
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.outputs import TOOLCHAIN_FILE, ToolchainRecord
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    import subprocess

CAPABILITY = "build/boards"
# The board-neutral flags a toolchain records (config/toolchain.seed).
NEUTRAL_CFLAGS = (
    "-Os -pipe -mcpu=generic -Warray-bounds -Wuninitialized -Wmaybe-uninitialized"
    " -Wstrict-aliasing -Wuse-after-free -Wdangling-pointer -Wshift-negative-value"
    " -fno-caller-saves -fno-plt -O3 -fhonour-copts"
)
LIBC = b"the toolchain's C library"
# The stand-in Rust standard library for the target, in
# staging_dir/hostpkg/lib/rustlib.
RUST_STD = Path("aarch64-unknown-linux-musl/lib/libstd.rlib")
RUST_STD_CONTENT = b"Rust's standard library"


@spec(CAPABILITY, "One toolchain shared by the boards", "Toolchain free of board flags")
def test_the_toolchain_carries_no_board_flags(build_output: Path) -> None:
    builds = builds_beside(build_output)
    toolchains = {read_manifest(build).toolchain_cflags for _, build in builds}
    assert len(toolchains) == 1, toolchains
    flags = set(toolchains.pop())
    assert "-mcpu=generic" in flags
    assert not {f"-mcpu={board.cpu}" for board in load_all()} & flags


def _tree_with_toolchain(
    workdir: Path, board: Board, record: ToolchainRecord | None
) -> Path:
    """Write a stand-in tree for ``board`` with toolchain ``record``.

    Its Makefile answers build.sh's val.* queries and marks any build it
    is asked for.
    """
    tree = workdir / "openwrt"
    toolchain = tree / "staging_dir" / "toolchain"
    (toolchain / "lib").mkdir(parents=True)
    (toolchain / "lib" / "libc.so").write_bytes(LIBC)
    rust_std = tree / "staging_dir" / "hostpkg" / "lib" / "rustlib" / RUST_STD
    rust_std.parent.mkdir(parents=True)
    rust_std.write_bytes(RUST_STD_CONTENT)
    if record is not None:
        write_json(toolchain / TOOLCHAIN_FILE, record)
    (tree / ".config").write_text(
        f'CONFIG_BUILD_SUFFIX="{board.id}"\n', encoding="utf-8"
    )
    (tree / "Makefile").write_text(
        f"TOOLCHAIN_DIR := {toolchain}\n"
        "BUILD_DIR := $(CURDIR)/build_dir\n"
        "STAGING_DIR := $(CURDIR)/staging_dir\n"
        "OUTPUT_DIR := $(CURDIR)/bin\n"
        "BIN_DIR := $(OUTPUT_DIR)/targets\n"
        ".DEFAULT_GOAL := world\n"
        "val.%:\n\t@echo '$($*)'\n"
        "download:\n\t@:\n"
        "world:\n\t@touch $(CURDIR)/built\n"
        # COMPILED (from the environment) logs a host build the build
        # compiled.
        "\t@[ -z '$(COMPILED)' ] ||"
        " printf '1\\tbegin\\thost-compile\\t%s\\n' '$(COMPILED)'"
        " >>'$(BUILD_TIME_LOG)'\n",
        encoding="utf-8",
    )
    return tree


def _rust_std_hash() -> str:
    """Return the hash toolchain_rust_std makes of the stand-in std.

    toolchain_rust_std is in scripts/lib/toolchain.sh.
    """
    listing = f"{hashlib.sha256(RUST_STD_CONTENT).hexdigest()}  ./{RUST_STD}\n"
    return hashlib.sha256(listing.encode()).hexdigest()


# The fingerprints of the host environment the tests' scripts run in,
# whatever the tests themselves run in, and of another one.
ENVIRONMENT = "0000000000000000000000000000000b-orbyt-build-inputs"
OTHER_ENVIRONMENT = "0000000000000000000000000000000a-orbyt-build-inputs"


def _script_env(workdir: Path, **extra: str) -> dict[str, str]:
    """Return the environment of a build script run on ``workdir``.

    Its host environment is ENVIRONMENT.
    """
    return {
        **os.environ,
        "ORBYT_WORKDIR": str(workdir),
        "ORBYT_BUILD_INPUTS": f"/nix/store/{ENVIRONMENT}",
        **extra,
    }


def _neutral_record() -> ToolchainRecord:
    """Return a board-neutral toolchain's record, with stand-in libs."""
    return ToolchainRecord.model_validate(
        {
            "cflags": NEUTRAL_CFLAGS,
            "libc": hashlib.sha256(LIBC).hexdigest(),
            "environment": ENVIRONMENT,
            "rust_std": _rust_std_hash(),
        }
    )


def _board_toolchains() -> list[tuple[str, ToolchainRecord | None, str | None]]:
    neutral = _neutral_record()
    return [
        ("neutral", neutral, None),
        ("no-record", None, "has no record of its flags"),
        *(
            (
                f"{board.id}-mcpu",
                neutral.model_copy(
                    update={"cflags": (*neutral.cflags, f"-mcpu={board.cpu}")}
                ),
                f"built with {board.id}'s -mcpu={board.cpu}",
            )
            for board in load_all()
        ),
        (
            "other-libc",
            neutral.model_copy(update={"libc": "0" * 64}),
            "C library is not the one its record names",
        ),
        (
            "other-rust-std",
            neutral.model_copy(update={"rust_std": "0" * 64}),
            "Rust's standard library is not the one the toolchain's record names",
        ),
        (
            "other-environment",
            neutral.model_copy(update={"environment": OTHER_ENVIRONMENT}),
            "built in another host environment",
        ),
    ]


@dataclass(frozen=True, slots=True)
class Found:
    """A toolchain toolchain-build finds, and what it should build.

    The toolchain is recorded with LIBC.
    """

    libc: bytes | None = LIBC
    cflags: str = NEUTRAL_CFLAGS
    rust_std: bytes = RUST_STD_CONTENT
    environment: str | None = None
    rebuilt: bool = False
    rust_rebuilt: bool = False


def _tree_to_build_toolchain(
    workdir: Path, found: Found, *, recorded: bool = True
) -> Path:
    """Write a stand-in tree whose toolchain is ``found``'s.

    The toolchain holds ``found.libc``, and when ``recorded`` a record
    of LIBC's, which names ``found.cflags``, ``found.environment`` (the
    tests' own unless given) and the stand-in Rust library, which the
    tree holds as ``found.rust_std``. The tree's Makefile answers
    toolchain-build.sh's val.* queries, installs a stand-in ccache with
    the tools, builds a toolchain with LIBC for its C library only where
    there is none, and installs the Rust library only where there is
    none, as make does; it marks the tree when it builds either.
    RUST_FAILS (from the environment) fails Rust's build.
    """
    tree = workdir / "openwrt"
    toolchain = tree / "staging_dir" / "toolchain"
    rustlib = tree / "staging_dir" / "hostpkg" / "lib" / "rustlib"
    tree.mkdir()
    (tree / "feeds.conf").touch()
    neutral = workdir / "neutral-libc.so"
    neutral.write_bytes(LIBC)
    neutral_std = workdir / "neutral-libstd.rlib"
    neutral_std.write_bytes(RUST_STD_CONTENT)
    ccache = workdir / "ccache"
    ccache.write_text("#!/bin/sh\n", encoding="utf-8")
    if found.libc is not None:
        (toolchain / "lib").mkdir(parents=True)
        (toolchain / "lib" / "libc.so").write_bytes(found.libc)
    (rustlib / RUST_STD).parent.mkdir(parents=True)
    (rustlib / RUST_STD).write_bytes(found.rust_std)
    if recorded:
        toolchain.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(LIBC).hexdigest()
        write_json(
            toolchain / TOOLCHAIN_FILE,
            ToolchainRecord.model_validate(
                {
                    "cflags": found.cflags,
                    "libc": digest,
                    "environment": found.environment or ENVIRONMENT,
                    "rust_std": _rust_std_hash(),
                }
            ),
        )
    (tree / "Makefile").write_text(
        f"TOOLCHAIN_DIR := {toolchain}\n"
        f"RUSTLIB := {rustlib}\n"
        f"TARGET_CFLAGS := {NEUTRAL_CFLAGS}\n"
        "val.%:\n\t@echo '$($*)'\n"
        "defconfig package/feeds/packages/golang/host/compile:\n\t@:\n"
        "tools/install:\n"
        f"\t@install -D -m 755 {ccache} $(CURDIR)/staging_dir/host/bin/ccache\n"
        "toolchain/install:\n"
        "\t@[ -f $(TOOLCHAIN_DIR)/lib/libc.so ] || { mkdir -p $(TOOLCHAIN_DIR)/lib"
        f" && cp {neutral} $(TOOLCHAIN_DIR)/lib/libc.so && touch $(CURDIR)/built; }}\n"
        "package/feeds/packages/rust/host/clean:\n\t@rm -rf $(RUSTLIB)\n"
        "package/feeds/packages/rust/host/compile:\n"
        "\t@[ -z '$(RUST_FAILS)' ]\n"
        f"\t@[ -f $(RUSTLIB)/{RUST_STD} ] ||"
        f" {{ mkdir -p $(RUSTLIB)/{RUST_STD.parent}"
        f" && cp {neutral_std} $(RUSTLIB)/{RUST_STD}"
        " && touch $(CURDIR)/rust-built; }\n"
        "$(TOOLCHAIN_DIR)/stamp/.toolchain_compile:\n\t@mkdir -p $(@D) && touch $@\n",
        encoding="utf-8",
    )
    return tree


def _toolchain_build(tree: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return process.result(
        REPO_DIR / "scripts" / "toolchain-build.sh", env=_script_env(tree.parent, **env)
    )


@spec(
    CAPABILITY,
    "A toolchain built anew when it is not the configuration's",
    "Rebuild a changed toolchain",
)
@pytest.mark.parametrize(
    "found",
    [
        pytest.param(Found(), id="as recorded"),
        pytest.param(
            Found(
                libc=b"a C library built with a board's -mcpu",
                rebuilt=True,
                rust_rebuilt=True,
            ),
            id="changed",
        ),
        pytest.param(Found(libc=None, rebuilt=True, rust_rebuilt=True), id="none"),
        pytest.param(
            Found(cflags=f"{NEUTRAL_CFLAGS} -O2", rebuilt=True, rust_rebuilt=True),
            id="other flags",
        ),
        pytest.param(
            Found(
                rust_std=b"a Rust library built with a board's -mcpu", rust_rebuilt=True
            ),
            id="other Rust library",
        ),
        pytest.param(
            Found(environment=OTHER_ENVIRONMENT, rebuilt=True, rust_rebuilt=True),
            id="other environment",
        ),
    ],
)
def test_a_changed_toolchain_is_built_anew(found: Found, tmp_path: Path) -> None:
    tree = _tree_to_build_toolchain(tmp_path, found)
    # A host tool, which only a build in another environment removes.
    tool = tree / "staging_dir" / "host" / "bin" / "bison"
    tool.parent.mkdir(parents=True)
    tool.touch()
    result = _toolchain_build(tree)
    assert result.returncode == 0, result.stderr
    assert (tree / "built").exists() == found.rebuilt, result.stderr
    assert (tree / "rust-built").exists() == found.rust_rebuilt, result.stderr
    assert tool.exists() == (found.environment is None), result.stderr
    toolchain = tree / "staging_dir" / "toolchain"
    assert (toolchain / "lib" / "libc.so").read_bytes() == LIBC
    assert read_json(toolchain / TOOLCHAIN_FILE, ToolchainRecord) == _neutral_record()


@spec(
    CAPABILITY,
    "A toolchain built anew when it is not the configuration's",
    "Keep the cross toolchain when Go or Rust fails",
)
def test_a_failed_rust_build_keeps_the_cross_toolchain(tmp_path: Path) -> None:
    tree = _tree_to_build_toolchain(tmp_path, Found(libc=None), recorded=False)
    record = tree / "staging_dir" / "toolchain" / TOOLCHAIN_FILE
    cross = _neutral_record().model_copy(update={"rust_std": None})
    failed = _toolchain_build(tree, RUST_FAILS="1")
    assert failed.returncode != 0
    assert (tree / "built").exists(), failed.stderr
    # The cross toolchain is recorded as soon as it is built, Rust's
    # library not yet.
    assert read_json(record, ToolchainRecord) == cross
    (tree / "built").unlink()
    result = _toolchain_build(tree)
    assert result.returncode == 0, result.stderr
    assert not (tree / "built").exists(), result.stderr
    assert (tree / "rust-built").exists(), result.stderr
    assert read_json(record, ToolchainRecord) == _neutral_record()


@spec(
    CAPABILITY,
    "A toolchain built anew when it is not the configuration's",
    "A toolchain built for a board",
)
@pytest.mark.parametrize(
    ("record", "refusal"),
    [
        pytest.param(record, refusal, id=name)
        for name, record, refusal in _board_toolchains()
    ],
)
def test_a_board_toolchain_is_refused(
    record: ToolchainRecord | None, refusal: str | None, tmp_path: Path
) -> None:
    board = load_all()[0]
    tree = _tree_with_toolchain(tmp_path, board, record)
    result = process.result(
        REPO_DIR / "scripts" / "build.sh", board.id, env=_script_env(tmp_path)
    )
    # A refused toolchain stops the build before anything is built; a
    # board-neutral one lets it start.
    assert (tree / "built").exists() == (refusal is None), result.stderr
    if refusal is not None:
        assert result.returncode != 0
        assert refusal in result.stderr
        assert "just toolchain-build" in result.stderr


@spec(CAPABILITY, "One toolchain shared by the boards", "Boards share the toolchain")
def test_a_board_build_that_compiles_the_toolchain_fails(tmp_path: Path) -> None:
    board = load_all()[0]
    tree = _tree_with_toolchain(tmp_path, board, _neutral_record())
    result = process.result(
        REPO_DIR / "scripts" / "build.sh",
        board.id,
        env=_script_env(tmp_path, COMPILED="package/feeds/packages/rust"),
    )
    assert (tree / "built").exists()
    assert result.returncode != 0
    assert "compiled part of the toolchain" in result.stderr
    assert "package/feeds/packages/rust [host-compile]" in result.stderr
