"""A build's manifest (scripts/lib/manifest.sh)."""

import hashlib
import json
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.repository import TESTS_DIR
from orbyt_tests.model.shell import library

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path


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


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("commit", "not-a-commit"),
        ("commit_date", "2026/10/09"),
        ("openwrt_head", "f879fa1"),
        ("patches_sha256", "0" * 63),
        ("upstream_lock_sha256", "g" * 64),
        ("kernel_version", "../bad"),
    ],
)
def test_manifest_provenance_check_rejects_malformed_fields(
    tmp_path: Path, field: str, value: str
) -> None:
    fixture = json.loads(
        (TESTS_DIR / "fixtures" / "manifest.json").read_text(encoding="utf-8")
    )
    valid = tmp_path / "valid.json"
    valid.write_text(json.dumps(fixture), encoding="utf-8")
    checked = library("manifest", 'manifest_provenance_check "$1"', str(valid))
    assert checked.returncode == 0, checked.stderr
    dirty = tmp_path / "dirty.json"
    dirty.write_text(
        json.dumps(fixture | {"commit": f"{fixture['commit']}-dirty"}),
        encoding="utf-8",
    )
    assert (
        library("manifest", 'manifest_provenance_check "$1"', str(dirty)).returncode
        == 0
    )
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(fixture | {field: value}), encoding="utf-8")
    refused = library("manifest", 'manifest_provenance_check "$1"', str(bad))
    assert refused.returncode != 0
    assert "lacks valid source provenance" in refused.stderr
