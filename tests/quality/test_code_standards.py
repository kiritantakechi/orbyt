"""quality/code-standards: one command enforces every rule.

The command catches each violation.
"""

import importlib
import os
import pkgutil
import re
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

import orbyt_tests
from orbyt_tests import spec
from orbyt_tests.model import git
from orbyt_tests.model.repository import REPO_DIR, repository_files

if TYPE_CHECKING:
    from pathlib import Path

CAPABILITY = "quality/code-standards"
SYMMETRIC_VERBS = (("mount", "unmount"), ("pack", "unpack"))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Return a scratch copy of the repository.

    The copy is a git work tree with nothing committed.
    """
    copy = tmp_path / "repo"
    for name in repository_files():
        (copy / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_DIR / name, copy / name)
    git.run(copy, "init", "-q")
    return copy


def _run(repo: Path, script: str, *names: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(repo / "scripts" / script), *names],
        capture_output=True,
        encoding="utf-8",
        check=False,
        env={**os.environ, "UV_OFFLINE": "1"},
    )


def _break_indentation(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    broken = re.sub(r"^\t(\S)", r"  \1", text, count=1, flags=re.MULTILINE)
    assert broken != text
    path.write_text(broken, encoding="utf-8")


@spec(CAPABILITY, "Uniform formatting", "Unformatted code committed")
def test_unformatted_shell_fails(repo: Path) -> None:
    _break_indentation(repo / "scripts" / "fetch.sh")
    result = _run(repo, "check.sh", "shfmt")
    assert result.returncode != 0
    assert "FAIL  shfmt" in result.stdout
    assert re.search(r"^\+\t", result.stdout, re.MULTILINE), result.stdout


@spec(
    CAPABILITY,
    "The formatters see what the checks see",
    "A preinit hook badly indented",
)
def test_fmt_formats_the_preinit_hooks_check_checks(repo: Path) -> None:
    # A hook preinit sources: no extension and no interpreter line.
    _break_indentation(
        repo
        / "feed"
        / "utils"
        / "orbyt-ab"
        / "files"
        / "lib"
        / "preinit"
        / "81_orbyt_ab_environment"
    )
    assert _run(repo, "check.sh", "shfmt").returncode != 0
    formatted = _run(repo, "fmt.sh", "shfmt")
    assert formatted.returncode == 0, formatted.stderr
    checked = _run(repo, "check.sh", "shfmt")
    assert checked.returncode == 0, checked.stdout


@spec(CAPABILITY, "All static checks pass", "New static check warning")
def test_shellcheck_warning_fails(repo: Path) -> None:
    with (repo / "scripts" / "fmt.sh").open("a", encoding="utf-8") as script:
        script.write("echo $HOME\n")
    result = _run(repo, "check.sh", "shellcheck")
    assert result.returncode != 0
    assert re.search(r"In scripts/fmt\.sh line \d+:", result.stdout), result.stdout
    assert "SC2250" in result.stdout


@spec(
    CAPABILITY,
    "Device code handles structured data in ucode",
    "jsonfilter in a device script",
)
def test_jsonfilter_in_device_code_fails(repo: Path) -> None:
    script = repo / "files" / "etc" / "uci-defaults" / "91-orbyt-datapath"
    with script.open("a", encoding="utf-8") as appended:
        appended.write("up=$(ifstatus wan | jsonfilter -e @.up)\n")
    line = len(script.read_text(encoding="utf-8").splitlines())
    result = _run(repo, "check.sh", "forbidden-patterns")
    assert result.returncode != 0
    assert "FAIL  forbidden-patterns" in result.stdout
    assert f"files/etc/uci-defaults/91-orbyt-datapath:{line}:" in result.stdout
    assert "no jsonfilter, jshn or /etc/opkg" in result.stderr


@spec(CAPABILITY, "Common script skeleton", "New script added")
def test_new_script_without_skeleton_fails(repo: Path) -> None:
    script = repo / "scripts" / "thing-probe.sh"
    header = (
        "#!/bin/sh\n"
        "# thing-probe: probe the skeleton check.\n"
        "# Usage: scripts/thing-probe.sh\n"
    )
    script.write_text(header + "echo probe\n", encoding="utf-8")
    script.chmod(0o755)
    result = _run(repo, "check.sh", "skeleton")
    assert result.returncode != 0
    assert "scripts/thing-probe.sh: the body must start with" in result.stderr
    assert "scripts/thing-probe.sh: no just recipe named thing-probe" in result.stderr


@spec(
    CAPABILITY,
    "Every shell function introduced by its name",
    "A function without its comment",
)
def test_a_function_without_its_comment_fails(repo: Path) -> None:
    module = repo / "scripts" / "lib" / "core.sh"
    text = module.read_text(encoding="utf-8")
    named = "# require_root: fail unless"
    assert named in text
    module.write_text(text.replace(named, "# Fail unless"), encoding="utf-8")
    result = _run(repo, "check.sh", "skeleton")
    assert result.returncode != 0
    assert "FAIL  skeleton" in result.stdout
    assert (
        "scripts/lib/core.sh: require_root() needs a comment above it"
        " that starts '# require_root'" in result.stderr
    ), result.stderr


@spec(
    CAPABILITY,
    "Init scripts set what rpcd reads where it reads it",
    "A setting past rpcd's reach",
)
def test_an_init_script_s_setting_past_rpcd_s_reach_fails(repo: Path) -> None:
    script = repo / "feed" / "utils" / "orbyt-sync" / "files" / "etc" / "init.d"
    script /= "orbyt-sync"
    text = script.read_text(encoding="utf-8")
    # Four more lines of the header push USE_PROCD to line 13.
    header = "# daily as well.\n"
    assert header in text
    script.write_text(text.replace(header, header + "#\n" * 4), encoding="utf-8")
    result = _run(repo, "check.sh", "skeleton")
    assert result.returncode != 0
    assert "FAIL  skeleton" in result.stdout
    where = "feed/utils/orbyt-sync/files/etc/init.d/orbyt-sync"
    assert (
        f"{where}: sets USE_PROCD past line 11, where rpcd no longer reads"
        in result.stderr
    ), result.stderr


@spec(
    CAPABILITY,
    "Scripts load what they call",
    "Script calls a function it does not load",
)
def test_a_call_without_its_module_fails(repo: Path) -> None:
    # fetch.sh calls fetch_locked, of the upstream module, which it
    # stops loading.
    script = repo / "scripts" / "fetch.sh"
    text = script.read_text(encoding="utf-8")
    assert "\nuse boards upstream\n" in text
    script.write_text(
        text.replace("\nuse boards upstream\n", "\nuse boards\n"), encoding="utf-8"
    )
    result = _run(repo, "check.sh", "modules")
    assert result.returncode != 0
    assert "FAIL  modules" in result.stdout
    assert (
        "scripts/fetch.sh: calls fetch_locked without loading upstream" in result.stderr
    )


@spec(
    CAPABILITY,
    "No dead code in the host-side code",
    "Library function that nothing calls",
)
def test_a_library_function_that_nothing_calls_fails(repo: Path) -> None:
    # Named here only as it is put together: a test that names a
    # function calls it.
    word = "spent"
    name = f"time_{word}"
    with (repo / "scripts" / "lib" / "timing.sh").open("a", encoding="utf-8") as module:
        module.write(f"\n# {name}: what nothing calls.\n{name}() (\n\techo 0\n)\n")
    result = _run(repo, "check.sh", "modules")
    assert result.returncode != 0
    assert "FAIL  modules" in result.stdout
    assert f"scripts/lib/timing.sh: nothing calls {name}" in result.stderr


@spec(CAPABILITY, "Modules read top-down", "A helper below its caller")
def test_a_helper_below_its_caller_fails(repo: Path) -> None:
    probe = repo / "tests" / "unit" / "test_order_probe.py"
    probe.write_text(
        '"""A test above its helper."""\n\n\n'
        "def test_probe() -> None:\n"
        "    assert _helper()\n\n\n"
        "def _helper() -> bool:\n"
        "    return True\n",
        encoding="utf-8",
    )
    result = _run(repo, "check.sh", "order")
    assert result.returncode != 0
    assert "FAIL  order" in result.stdout
    assert (
        "tests/unit/test_order_probe.py: _helper comes after test_probe,"
        " which calls it" in result.stderr
    ), result.stderr


@spec(CAPABILITY, "Layered test harness", "Harness module imports from a higher layer")
def test_an_import_from_a_higher_layer_fails(repo: Path) -> None:
    # A module of the model layer that reaches up to the device layer.
    with (repo / "tests" / "orbyt_tests" / "model" / "poll.py").open(
        "a", encoding="utf-8"
    ) as module:
        module.write("\nfrom orbyt_tests.device.router import Router\n")
    result = _run(repo, "check.sh", "tach")
    assert result.returncode != 0
    assert "FAIL  tach" in result.stdout
    # tach reports on stderr: the module, and what it imports.
    assert "orbyt_tests/model/poll.py" in result.stderr, result.stderr
    assert "orbyt_tests.device.router" in result.stderr, result.stderr


@spec(
    CAPABILITY,
    "No dead code in the host-side code",
    "Harness module that nothing imports",
)
def test_a_harness_module_that_nothing_imports_fails(repo: Path) -> None:
    orphan = repo / "tests" / "orbyt_tests" / "model" / "orphan.py"
    orphan.write_text('"""A module that nothing imports."""\n', encoding="utf-8")
    result = _run(repo, "check.sh", "spec-coverage")
    assert result.returncode != 0
    assert "FAIL  spec-coverage" in result.stdout
    output = result.stdout + result.stderr
    assert (
        "orbyt_tests/model/orphan.py: no harness module or test imports it" in output
    ), output


@spec(CAPABILITY, "Symmetric naming", "Unpaired operation")
def test_paired_operations_are_complete() -> None:
    recipes = set(
        subprocess.run(
            ["just", "--justfile", str(REPO_DIR / "justfile"), "--summary"],
            capture_output=True,
            encoding="utf-8",
            check=True,
        ).stdout.split()
    )
    assert {"workdir-mount", "workdir-unmount"} <= recipes
    for verb, counterpart in SYMMETRIC_VERBS:
        for recipe in recipes:
            for one, other in ((verb, counterpart), (counterpart, verb)):
                if recipe.endswith(f"-{one}"):
                    assert f"{recipe.removesuffix(one)}{other}" in recipes, recipe


@spec(CAPABILITY, "One command to check and format", "Format then check")
def test_fmt_then_check_passes(repo: Path) -> None:
    _break_indentation(repo / "scripts" / "fetch.sh")
    flake = repo / "flake.nix"
    flake.write_text(
        flake.read_text(encoding="utf-8").replace("  outputs =", "  outputs  =", 1),
        encoding="utf-8",
    )
    module = repo / "tests" / "orbyt_tests" / "model" / "data.py"
    module.write_text(
        module.read_text(encoding="utf-8").replace(
            "import tomllib\n", "import   tomllib\n", 1
        ),
        encoding="utf-8",
    )
    formatting = ("shfmt", "nixfmt", "ruff-format")
    assert _run(repo, "check.sh", *formatting).returncode != 0
    assert _run(repo, "fmt.sh", *formatting).returncode == 0
    result = _run(repo, "check.sh", *formatting)
    assert result.returncode == 0, result.stdout + result.stderr


# Every module of the harness, and through them every dependency the
# tests use: a free-threaded build of a dependency can still turn the
# GIL back on, for the whole process, when it is imported (python-style
# D1).
@spec(
    CAPABILITY,
    "Python on the free-threaded interpreter",
    "A dependency turns the GIL back on",
)
def test_the_harness_leaves_the_gil_off() -> None:
    prefix = f"{orbyt_tests.__name__}."
    for module in pkgutil.walk_packages(orbyt_tests.__path__, prefix):
        importlib.import_module(module.name)
    assert sys.version_info[:2] == (3, 15)
    assert sys.abi_info.free_threaded
    assert not sys._is_gil_enabled()


@spec(
    CAPABILITY,
    "Text I/O names its encoding",
    "A test writes text without naming its encoding",
)
def test_a_default_encoding_fails_the_test(repo: Path) -> None:
    probe = repo / "tests" / "unit" / "test_encoding_probe.py"
    probe.write_text(
        "from pathlib import Path\n"
        "\n"
        "\n"
        "def test_note(tmp_path: Path) -> None:\n"
        '    (tmp_path / "note").write_text("note")\n',
        encoding="utf-8",
    )
    result = _run(repo, "unit-test.sh", "-k", "test_note")
    assert result.returncode != 0
    assert "FAILED unit/test_encoding_probe.py::test_note" in result.stdout
    assert "EncodingWarning: 'encoding' argument not specified" in result.stdout
