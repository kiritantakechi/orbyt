"""Run the shell library's functions and awk programs.

The library is scripts/lib/ (module-boundaries D1, D3).
"""

import os
from typing import TYPE_CHECKING

from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Mapping
    from pathlib import Path

LIBRARY = REPO_DIR / "scripts" / "lib"
CORE = LIBRARY / "core.sh"
# core.sh finds the repository from the path of the script that loads
# it: here, one beside the scripts.
SCRIPT = REPO_DIR / "scripts" / "test"


def clean_environment(**env: str) -> dict[str, str]:
    """Return this process's environment, without a work directory.

    ``env`` is added to it.
    """
    environment = {
        name: value for name, value in os.environ.items() if name != "ORBYT_WORKDIR"
    }
    return {**environment, **env}


def library(
    modules: str,
    command: str,
    *args: str,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``command`` in sh with core and ``modules`` loaded.

    ``args`` are its arguments.
    """
    script = f'. "{CORE}" && use {modules} && {command}'
    return process.result("sh", "-c", script, SCRIPT, *args, cwd=cwd, env=env)


def awk_program(
    name: str,
    *args: str,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the library's awk program ``name`` on ``args``.

    It runs in the C locale, as its module does.
    """
    return process.result(
        "awk",
        "-f",
        LIBRARY / name,
        *args,
        cwd=cwd,
        env={**os.environ, **(env or {}), "LC_ALL": "C"},
    )
