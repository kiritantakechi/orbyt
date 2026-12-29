"""quality/code-standards: one command enforces every rule.

The command catches each violation.
"""

import importlib
import os
import pkgutil
import re
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import orbyt_tests
from orbyt_tests import spec
from orbyt_tests.model import git, process
from orbyt_tests.model.repository import REPO_DIR, repository_files

if TYPE_CHECKING:
    import subprocess

CAPABILITY = "quality/code-standards"
SYMMETRIC_VERBS = (("mount", "unmount"), ("pack", "unpack"))
# Rust workspace source and shared target directory used by scratch
# check and unit-test runs.
RUST_SOURCE = "crates/orbyt-daemon/src/lib.rs"
RUST_TARGET = REPO_DIR / "crates" / "target"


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


def _run(
    repo: Path, script: str, *names: str, **environment: str
) -> subprocess.CompletedProcess[str]:
    """Run one of the copy's scripts; what it said, as plain text.

    uv and cargo stay offline: the tests run with no network, and take
    the packages and crates scripts/test.sh fetched before. NO_COLOR
    keeps the checks' colours out of what the tests read: on a CI
    runner zizmor colours its report even into a pipe.
    """
    offline = {"UV_OFFLINE": "1", "CARGO_NET_OFFLINE": "true"}
    return process.result(
        repo / "scripts" / script,
        *names,
        env={**os.environ, **offline, "NO_COLOR": "1", **environment},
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


@spec(CAPABILITY, "No secret in what is committed", "A secret in a new file")
def test_a_secret_in_a_new_file_fails(repo: Path) -> None:
    git.commit(repo, "the copy")
    assert _run(repo, "check.sh", "gitleaks").returncode == 0
    # In two parts, as this file is scanned too.
    token = "ghp" + "_" + "x7Kq2mVb9TzR4wLc8NpY1sDf6HgJ3aQe5UuI"
    (repo / "scripts" / "new.sh").write_text(f"token={token}\n", encoding="utf-8")
    result = _run(repo, "check.sh", "gitleaks")
    assert result.returncode != 0
    assert "FAIL  gitleaks" in result.stdout
    said = result.stdout + result.stderr
    assert "scripts/new.sh" in said
    assert token not in said


@spec(CAPABILITY, "No secret in what is committed", "Files that cannot be scanned")
@pytest.mark.parametrize("failing", ["-cf", "-xf"])
def test_files_that_cannot_be_scanned_fail(
    repo: Path, tmp_path: Path, failing: str
) -> None:
    git.commit(repo, "the copy")
    tar = tmp_path / "bin" / "tar"
    tar.parent.mkdir()
    tar.write_text(
        f'#!/bin/sh\n[ "$1" != {failing} ] || exit 1\n'
        f'exec {shutil.which("tar")} "$@"\n',
        encoding="utf-8",
    )
    tar.chmod(0o755)
    path = f"{tar.parent}{os.pathsep}{os.environ['PATH']}"
    result = _run(repo, "check.sh", "gitleaks", PATH=path)
    assert result.returncode != 0
    assert "FAIL  gitleaks" in result.stdout


@spec(CAPABILITY, "No secret in what is committed", "A history that cannot be read")
def test_a_history_that_cannot_be_read_fails(repo: Path) -> None:
    first = git.commit(repo, "the copy")
    (repo / "README.md").unlink()
    git.commit(repo, "one file less")
    (repo / ".git" / "objects" / first[:2] / first[2:]).unlink()
    result = _run(repo, "check.sh", "gitleaks")
    assert result.returncode != 0
    assert "FAIL  gitleaks" in result.stdout


@spec(CAPABILITY, "All static checks pass", "A workflow on a dangerous trigger")
def test_a_workflow_on_a_dangerous_trigger_fails(repo: Path) -> None:
    (repo / ".github" / "workflows" / "probe.yml").write_text(
        "name: probe\n"
        "on:\n"
        "  pull_request_target:\n"
        "permissions: {}\n"
        "jobs:\n"
        "  probe:\n"
        "    runs-on: ubuntu-26.04\n"
        "    steps:\n"
        "      - run: echo probe\n",
        encoding="utf-8",
    )
    result = _run(repo, "check.sh", "zizmor")
    assert result.returncode != 0
    assert "FAIL  zizmor" in result.stdout
    assert "error[dangerous-triggers]" in result.stdout, result.stdout
    assert "--> .github/workflows/probe.yml:3:" in result.stdout


@spec(CAPABILITY, "All static checks pass", "A requirement past OpenSpec's limit")
def test_a_requirement_past_openspec_s_limit_fails(repo: Path) -> None:
    spec_file = repo / "openspec" / "specs" / "quality" / "code-standards" / "spec.md"
    text = spec_file.read_text(encoding="utf-8")
    last = "Any difference from the formatter output MUST fail the check."
    assert last in text
    padding = " Every formatter runs on every file it knows." * 8
    spec_file.write_text(text.replace(last, last + padding), encoding="utf-8")
    result = _run(repo, "check.sh", "openspec")
    assert result.returncode != 0
    assert "FAIL  openspec" in result.stdout
    assert "✗ spec/quality/code-standards" in result.stdout, result.stdout
    assert "Requirement text is very long (>500 characters)" in result.stdout


@spec(
    CAPABILITY,
    "LuCI JavaScript linted as LuCI loads it",
    "A view uses a class it does not require",
)
def test_a_view_using_a_class_it_does_not_require_fails(repo: Path) -> None:
    view = "feed/luci/luci-app-einat/htdocs/luci-static/resources/view/einat/einat.js"
    text = (repo / view).read_text(encoding="utf-8")
    assert "'require form';\n" in text
    text = text.replace("'require form';\n", "")
    (repo / view).write_text(text, encoding="utf-8")
    line = next(
        number
        for number, content in enumerate(text.splitlines(), start=1)
        if "form." in content
    )
    result = _run(repo, "check.sh", "eslint")
    assert result.returncode != 0
    assert "FAIL  eslint" in result.stdout
    assert view in result.stdout, result.stdout
    assert re.search(
        rf"^\s+{line}:\d+\s+error\s+'form' is not defined\s+no-undef$",
        result.stdout,
        re.MULTILINE,
    ), result.stdout


@spec(CAPABILITY, "Rust checked at its minimum version", "A Rust warning")
def test_a_rust_warning_fails(repo: Path) -> None:
    source = repo / RUST_SOURCE
    text = source.read_text(encoding="utf-8")
    # A binding returned as it is bound (clippy's let_and_return), on
    # the sixth line added.
    added = (
        "\n/// Two.\n#[must_use]\npub fn two() -> u8 {\n    let two = 2;\n    two\n}\n"
    )
    line = text.count("\n") + 6
    source.write_text(text + added, encoding="utf-8")
    result = _run(repo, "check.sh", "clippy", CARGO_TARGET_DIR=str(RUST_TARGET))
    assert result.returncode != 0
    assert "FAIL  clippy" in result.stdout
    report = result.stdout + result.stderr
    assert f"{RUST_SOURCE.removeprefix('crates/')}:{line}:" in report, report
    assert "clippy::let_and_return" in report


@spec(CAPABILITY, "Rust checked at its minimum version", "Unformatted Rust")
def test_unformatted_rust_fails(repo: Path) -> None:
    source = repo / RUST_SOURCE
    text = source.read_text(encoding="utf-8")
    broken = text.replace("    random::Random,", "    random :: Random,")
    assert broken != text
    source.write_text(broken, encoding="utf-8")
    result = _run(repo, "check.sh", "rustfmt")
    assert result.returncode != 0
    assert "FAIL  rustfmt" in result.stdout
    assert f"{source}:" in result.stdout, result.stdout
    formatted = _run(repo, "fmt.sh", "rustfmt")
    assert formatted.returncode == 0, formatted.stderr
    assert source.read_text(encoding="utf-8") == text


@spec(
    CAPABILITY,
    "Device ucode compiles as the router's",
    "A program imports a name its module does not export",
)
def test_an_import_its_module_does_not_export_fails(repo: Path) -> None:
    program = "feed/utils/orbyt-ab/files/usr/sbin/orbyt-healthcheck"
    text = (repo / program).read_text(encoding="utf-8")
    named = "import { RESULT, condition,"
    assert named in text
    (repo / program).write_text(
        text.replace(named, "import { RESULT, condition, nowhere,"), encoding="utf-8"
    )
    result = _run(repo, "check.sh", "ucode")
    assert result.returncode != 0
    assert "FAIL  ucode" in result.stdout
    assert f"error: {program}:" in result.stderr, result.stderr
    assert "does not export 'nowhere'" in result.stderr


@spec(
    CAPABILITY,
    "Device ucode compiles as the router's",
    "A host without the router's ucode",
)
def test_a_host_without_ucode_skips_its_check(repo: Path, tmp_path: Path) -> None:
    filtered: list[str] = []
    for index, entry in enumerate(os.environ["PATH"].split(os.pathsep)):
        if not entry or shutil.which("ucode", path=entry) is None:
            filtered.append(entry)
            continue
        mirror = tmp_path / f"bin-{index}"
        mirror.mkdir()
        for tool in Path(entry).iterdir():
            if tool.name != "ucode":
                (mirror / tool.name).symlink_to(tool)
        filtered.append(str(mirror))
    result = _run(repo, "check.sh", "ucode", PATH=os.pathsep.join(filtered))
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(r"^skip  ucode \(.+\)$", result.stdout, re.MULTILINE)
    assert "ok    ucode" not in result.stdout


@spec(
    CAPABILITY,
    "Device code handles structured data in ucode",
    "jsonfilter in a device script",
)
def test_jsonfilter_in_device_code_fails(repo: Path) -> None:
    script = repo / "files" / "etc" / "uci-defaults" / "90-orbyt-defaults"
    with script.open("a", encoding="utf-8") as appended:
        appended.write("up=$(ifstatus wan | jsonfilter -e @.up)\n")
    line = len(script.read_text(encoding="utf-8").splitlines())
    result = _run(repo, "check.sh", "forbidden-patterns")
    assert result.returncode != 0
    assert "FAIL  forbidden-patterns" in result.stdout
    assert f"files/etc/uci-defaults/90-orbyt-defaults:{line}:" in result.stderr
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
    # Push USE_PROCD past line 11 while keeping START within reach.
    setting = "\nUSE_PROCD=1\n"
    assert setting in text
    script.write_text(
        text.replace(setting, "\n" + "#\n" * 6 + "USE_PROCD=1\n", 1),
        encoding="utf-8",
    )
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


@spec(
    CAPABILITY,
    "Documents name files that exist",
    "A document that names a file that is gone",
)
def test_a_document_that_names_a_file_that_is_gone_fails(repo: Path) -> None:
    readme = repo / "README.md"
    line = len(readme.read_text(encoding="utf-8").splitlines()) + 1
    with readme.open("a", encoding="utf-8") as document:
        document.write(
            "`tests/unit/test_split.py`, `unit/test_specs.py`, `split.yml`,"
            " `boards/<id>.json` and `scripts/{fetch,patch}.sh`.\n"
        )
    paths_check = repo / "tests" / "orbyt_tests" / "model" / "checks" / "paths.py"
    paths_check.write_text(
        paths_check.read_text(encoding="utf-8").replace(
            '"scripts/feeds",', '"scripts/feeds",\n        "scripts/stale-allowlist",'
        ),
        encoding="utf-8",
    )
    result = _run(repo, "check.sh", "paths")
    assert result.returncode != 0
    assert "FAIL  paths" in result.stdout
    reported = [name for name in result.stderr.splitlines() if "README.md" in name]
    assert reported == [
        f"error: README.md:{line}: {path} is not in the repository"
        for path in ("tests/unit/test_split.py", "split.yml")
    ]
    assert (
        "error: tests/orbyt_tests/model/checks/paths.py:"
        " scripts/stale-allowlist in ELSEWHERE is not named in any document"
        in result.stderr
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
        process.run("just", "--justfile", REPO_DIR / "justfile", "--summary").split()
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


@spec(
    CAPABILITY,
    "All static checks pass",
    "Historical design citation outside the archive",
)
def test_historical_design_citation_outside_the_archive_fails(repo: Path) -> None:
    # Assemble the citation dynamically so this test file stays clean.
    citation = "build-foundation " + "D" + "1"
    archived = (
        repo / "openspec" / "changes" / "archive" / "2026-01-01-demo" / "notes.md"
    )
    archived.parent.mkdir(parents=True, exist_ok=True)
    archived.write_text(f"Archived note ({citation}).\n", encoding="utf-8")
    script = repo / "scripts" / "fetch.sh"
    with script.open("a", encoding="utf-8") as handle:
        handle.write(f"# Historical scar ({citation}).\n")
    line = len(script.read_text(encoding="utf-8").splitlines())
    result = _run(repo, "check.sh", "forbidden-patterns")
    assert result.returncode != 0
    assert "FAIL  forbidden-patterns" in result.stdout
    assert f"scripts/fetch.sh:{line}:" in result.stderr
    assert "historical change decision citation" in result.stderr
    assert "openspec/changes/archive/" not in result.stderr


# Import every harness module and transitive dependency to verify that
# no extension re-enables the GIL for the process.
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
    result = _run(
        repo, "unit-test.sh", "-k", "test_note", CARGO_TARGET_DIR=str(RUST_TARGET)
    )
    assert result.returncode != 0
    assert "FAILED unit/test_encoding_probe.py::test_note" in result.stdout
    assert "EncodingWarning: 'encoding' argument not specified" in result.stdout
