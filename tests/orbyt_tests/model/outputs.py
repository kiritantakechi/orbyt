"""Pydantic schemas for build, toolchain, emulation and release records.

``scripts/build.sh`` writes ``manifest.json`` (carried in releases as
``<device>-manifest.json``), ``emu-prepare`` writes ``source.json``,
``scripts/toolchain-build.sh`` writes ``orbyt-toolchain.json``, and
``scripts/release-assemble.sh`` writes ``release.json``. Each is
validated strictly through ``orbyt_tests.model.data``.
"""

import hashlib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer
from pydantic_core import PydanticCustomError

MANIFEST_FILE = "manifest.json"
SOURCE_FILE = "source.json"
TOOLCHAIN_FILE = "orbyt-toolchain.json"
RELEASE_FILE = "release.json"
# The index of a board's kmods, in its build's outputs.
KMODS_INDEX = "targets/packages/packages.adb"

type SHA256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def sha256(path: Path) -> str:
    """Return the SHA-256 of a file, as the outputs record it."""
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def _split(flags: object) -> object:
    """Split the compiler flags the scripts write as one string.

    The split is the one the compiler applies.
    """
    if not isinstance(flags, str):
        kind, msg = "string_type", "compiler flags are one string"
        raise PydanticCustomError(kind, msg)
    return tuple(flags.split())


type Flags = Annotated[
    tuple[str, ...], BeforeValidator(_split), PlainSerializer(" ".join, return_type=str)
]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Stamp(_Record):
    """The release channel and monotonic sequence a manifest carries."""

    channel: Literal["stable", "candidate"]
    sequence: Annotated[int, Field(ge=1)]


class Manifest(_Record):
    """A build's manifest.

    It records which board was built, from what, with which flags, and
    its files; a signed one, the release it was signed as.
    """

    board: str
    device: str
    run: str
    profile: str
    build: str
    cflags: Flags
    kernel_cflags: Flags
    toolchain_cflags: Flags
    # Per-language flags evaluated from package builds: C flags with
    # OpenWrt's package.mk additions, Rust release opt-level and
    # RUSTFLAGS, and Go's GOARM64. Older drill-base manifests omit them.
    package_cflags: Flags | None = None
    rust_opt_level: str | None = None
    rustflags: Flags | None = None
    goarm64: str | None = None
    # Version of the toolchain's fortify headers governing
    # _FORTIFY_SOURCE checks; omitted in older drill-base manifests.
    fortify_headers: str | None = None
    upstream_lock_sha256: SHA256
    patches_sha256: SHA256
    # This repository's commit, -dirty when the checkout differed from
    # it in any file, an untracked one that is not ignored included.
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}(-dirty)?$")]
    # The day of that commit, in UTC, which a release's tag names.
    commit_date: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    openwrt_head: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    kernel_version: str
    vermagic: str
    files: dict[str, SHA256]
    release: Stamp | None = None


class EmulationSource(_Record):
    """What an emulator directory was made from.

    That is a build's factory image and firmware.
    """

    build: Path
    board: str
    image: Path
    image_sha256: SHA256
    firmware: Path
    firmware_sha256: SHA256


class ToolchainRecord(_Record):
    """Toolchain build metadata: flags, libc digest and host key.

    ``environment`` records the Nix store fingerprint at the end of
    ``ORBYT_BUILD_INPUTS``.
    """

    cflags: Flags
    libc: SHA256
    environment: Annotated[str, Field(pattern=r"^[0-9a-z]{32}-orbyt-build-inputs$")]


class Release(_Record):
    """A release: tag, prerelease flag, notes, boards and assets."""

    tag: Annotated[str, Field(min_length=1)]
    prerelease: bool
    notes: str
    boards: tuple[str, ...]
    assets: tuple[str, ...]
