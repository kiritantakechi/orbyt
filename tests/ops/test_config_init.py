"""ops/config-push: config-init's key for the secrets.

config-init runs on the workstation, with no router: it takes an age key
file's post-quantum key, or makes one.
"""

import os
import stat
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    from pathlib import Path

CAPABILITY = "ops/config-push"


def _workstation(tmp_path: Path, system: str) -> dict[str, str]:
    """Return the environment of a workstation of ``system`` (uname -s).

    Its home is ``tmp_path``/home, holding no key, and neither variable
    that names sops's key file is set.
    """
    directory = tmp_path / "bin"
    directory.mkdir()
    (directory / "uname").write_text(f"#!/bin/sh\necho {system}\n", encoding="utf-8")
    (directory / "uname").chmod(0o755)
    environment = {
        name: value
        for name, value in os.environ.items()
        if name not in {"SOPS_AGE_KEY_FILE", "XDG_CONFIG_HOME"}
    }
    return {
        **environment,
        "HOME": str(tmp_path / "home"),
        "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}",
    }


def _recipients(key: Path) -> list[str]:
    """Return the recipients of the key file's keys, in its order."""
    return process.run("age-keygen", "-y", key).split()


def _named(repository: Path) -> str:
    """Return the recipient the repository's .sops.yaml names."""
    sops = (repository / ".sops.yaml").read_text(encoding="utf-8")
    (recipient,) = [
        line.split(":", 1)[1].strip()
        for line in sops.splitlines()
        if line.strip().startswith("age:")
    ]
    return recipient


@spec(CAPABILITY, "A post-quantum key for the secrets", "A repository without a key")
@pytest.mark.parametrize(
    ("variable", "system", "place"),
    [
        ("SOPS_AGE_KEY_FILE", "Darwin", "keys/age.txt"),
        ("XDG_CONFIG_HOME", "Darwin", "xdg/sops/age/keys.txt"),
        (None, "Darwin", "Library/Application Support/sops/age/keys.txt"),
        (None, "Linux", ".config/sops/age/keys.txt"),
    ],
    ids=["SOPS_AGE_KEY_FILE", "XDG_CONFIG_HOME", "macOS", "Linux"],
)
def test_a_repository_without_a_key_gets_a_post_quantum_one(
    tmp_path: Path, variable: str | None, system: str, place: str
) -> None:
    environment = _workstation(tmp_path, system)
    home = tmp_path / "home"
    key = home / place
    if variable == "SOPS_AGE_KEY_FILE":
        environment[variable] = str(key)
    elif variable == "XDG_CONFIG_HOME":
        environment[variable] = str(home / "xdg")
    repository = tmp_path / "config"
    process.run(REPO_DIR / "scripts" / "config-init.sh", repository, env=environment)
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    (recipient,) = _recipients(key)
    assert recipient.startswith("age1pq1")
    assert _named(repository) == recipient
    process.run(
        "sops",
        "decrypt",
        repository / "secrets" / "secrets.enc.yaml",
        env={**environment, "SOPS_AGE_KEY_FILE": str(key)},
    )


@spec(
    CAPABILITY,
    "A post-quantum key for the secrets",
    "A key file of several keys",
)
def test_a_key_file_s_post_quantum_key_is_taken(tmp_path: Path) -> None:
    key = tmp_path / "keys.txt"
    process.run("age-keygen", "-pq=false", "-o", tmp_path / "x25519.txt")
    process.run("age-keygen", "-pq", "-o", tmp_path / "pq.txt")
    key.write_bytes(
        (tmp_path / "x25519.txt").read_bytes() + (tmp_path / "pq.txt").read_bytes()
    )
    environment = {**_workstation(tmp_path, "Linux"), "SOPS_AGE_KEY_FILE": str(key)}
    repository = tmp_path / "config"
    process.run(REPO_DIR / "scripts" / "config-init.sh", repository, env=environment)
    classical, post_quantum = _recipients(key)
    assert _named(repository) == post_quantum
    assert classical not in (repository / ".sops.yaml").read_text(encoding="utf-8")


@spec(
    CAPABILITY,
    "A post-quantum key for the secrets",
    "A key file without a post-quantum key",
)
def test_a_key_file_without_a_post_quantum_key_is_refused(tmp_path: Path) -> None:
    key = tmp_path / "keys.txt"
    process.run("age-keygen", "-pq=false", "-o", key)
    environment = {**_workstation(tmp_path, "Linux"), "SOPS_AGE_KEY_FILE": str(key)}
    repository = tmp_path / "config"
    result = subprocess.run(
        [REPO_DIR / "scripts" / "config-init.sh", repository],
        capture_output=True,
        encoding="utf-8",
        check=False,
        env=environment,
    )
    assert result.returncode != 0
    assert f"{key} holds no post-quantum key" in result.stderr
    assert not repository.exists()
