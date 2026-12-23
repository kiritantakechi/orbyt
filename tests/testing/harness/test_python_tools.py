"""testing/harness: the tests' own Python tools, locked and strict."""

import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.repository import TESTS_DIR

CAPABILITY = "testing/harness"


def _tool(name: str) -> str:
    """Path of a tool installed in the tests' virtual environment."""
    return str(Path(sys.executable).with_name(name))


def _wheel(directory: Path, name: str) -> Path:
    """Write a pure-Python wheel of ``name`` 1.0; return its path."""
    wheel = directory / f"{name}-1.0-py3-none-any.whl"
    dist_info = f"{name}-1.0.dist-info"
    files = {
        f"{name}/__init__.py": "",
        f"{dist_info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n",
        f"{dist_info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: orbyt-tests\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n"
        ),
    }
    record = "".join(f"{path},,\n" for path in files) + f"{dist_info}/RECORD,,\n"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path, content in files.items():
            archive.writestr(path, content)
        archive.writestr(f"{dist_info}/RECORD", record)
    return wheel


@spec(CAPABILITY, "Python toolchain locked by uv", "Lock file out of sync")
def test_stale_lock_is_rejected(tmp_path: Path) -> None:
    # Every script syncs or runs the tests project in locked mode ...
    scripts = (TESTS_DIR.parent / "scripts").glob("*.sh")
    uv_calls = [
        line
        for path in scripts
        for line in path.read_text(encoding="utf-8").splitlines()
        if re.search(r"\buv (sync|run)\b", line) and "--no-sync" not in line
    ]
    assert uv_calls
    assert all("--locked" in line for line in uv_calls), uv_calls
    # ... and locked mode refuses a declaration the lock does not match.
    # The project is self-contained (a local wheel), so this holds
    # without any network.
    project = tmp_path / "project"
    project.mkdir()
    pyproject = project / "pyproject.toml"
    pyproject.write_text(
        '[project]\nname = "probe-project"\nversion = "0"\ndependencies = []\n',
        encoding="utf-8",
    )
    uv = ("uv", "--offline", "--directory", str(project))
    subprocess.run([*uv, "lock"], check=True, capture_output=True)
    wheel = _wheel(tmp_path, "probe")
    pyproject.write_text(
        pyproject.read_text(encoding="utf-8").replace(
            "[]", f'["probe @ {wheel.as_uri()}"]'
        ),
        encoding="utf-8",
    )
    result = process.result(*uv, "sync", "--locked")
    assert result.returncode != 0
    assert "needs to be updated" in result.stderr


@spec(CAPABILITY, "Python toolchain locked by uv", "Type error")
def test_type_error_is_reported(tmp_path: Path) -> None:
    shutil.copy(TESTS_DIR / "ty.toml", tmp_path / "ty.toml")
    (tmp_path / "broken.py").write_text('count: int = "three"\n', encoding="utf-8")
    result = process.result(
        _tool("ty"), "check", "--output-format", "concise", "broken.py", cwd=tmp_path
    )
    assert result.returncode != 0
    assert "broken.py:1:" in result.stdout
