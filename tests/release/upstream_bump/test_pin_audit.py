"""release/upstream-bump: the report of the pins upstream.lock lacks.

The audit compares them with upstreams a stand-in answers for, and its
report goes below the bump's pull request text.
"""

import json
import os
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import git, process, upstreams
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.model.workflows import Workflow

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

CAPABILITY = "release/upstream-bump"
# The pins of a repository the pin audit reads (pin-audit D1): honk's
# tag, doona and einat by their versions, doona's pnpm.
PIN_FEED = frozendict(
    {
        "honk": (
            "HONK_TAG:=v0.1.0-beta.7\n"
            "PKG_SOURCE_URL:=https://codeload.github.com/daeuniverse/honk"
            "/tar.gz/refs/tags/$(HONK_TAG)?\n"
        ),
        "doona": (
            "PKG_VERSION:=0.1.0-rc.7\n"
            "PKG_SOURCE_URL:=https://codeload.github.com/Zakkaus/doona"
            "/tar.gz/refs/tags/v$(PKG_VERSION)?\n"
            "PNPM_VERSION:=11.15.1\n"
        ),
        "einat": (
            "PKG_VERSION:=0.2.0\n"
            "PKG_SOURCE_URL:=https://codeload.github.com/EHfive/einat-ebpf"
            "/tar.gz/refs/tags/v$(PKG_VERSION)?\n"
        ),
    }
)
# The lock's first entry, whose tools the host takes too.
OPENWRT = "openwrt/openwrt"
# npm's registry: the files below a directory, by their paths in it.
CURL = '#!/bin/sh\nfor url; do :; done\nexec cat "{npm}/${{url#https://*/}}"\n'
# The report's columns.
PIN_COLUMNS = ("pin", "ours", "upstream", "state")
# What honk's pinned tag pins of doona, and doona's of pnpm.
HONK_PINS = "BPF_LINKER_VERSION=0.11.0\nDOONA_VERSION=0.1.0-rc.7\n"
DOONA_PACKAGE = '{"packageManager": "pnpm@11.15.1+sha512.0123"}\n'


def _tagged(github: Path, name: str, tags: dict[str, dict[str, str]]) -> None:
    """Make the GitHub stand-in of the repository ``name``.

    Each of ``tags`` names a commit of its own that holds the files it
    maps, by their paths.
    """
    repository = github / f"{name}.git"
    repository.mkdir(parents=True)
    git.run(repository, "init", "-q", "-b", "main")
    for tag, files in tags.items():
        for path, content in files.items():
            (repository / path).parent.mkdir(parents=True, exist_ok=True)
            (repository / path).write_text(content, encoding="utf-8")
        git.run(repository, "add", "-A")
        upstreams.commit(repository, tag)
        git.run(repository, "tag", tag)


def _pin_audit(
    tmp_path: Path,
    tags: dict[str, dict[str, dict[str, str]]],
    *args: str | Path,
    feed: Mapping[str, str] = PIN_FEED,
    tools: Mapping[str, Mapping[str, str]] = frozendict(),
    openwrt: str = "0" * 40,
) -> str:
    """Run pin-audit.sh on a repository of these pins; its report.

    They are ``feed``'s, and those of the host's ``tools`` against
    OpenWrt at the commit ``openwrt``. GitHub is a directory of
    stand-ins, one for each repository ``tags`` names, with those tags,
    beside those already in ``tmp_path/github``, and npm's registry the
    files in ``tmp_path/npm``. ``args`` follow ``--root``.
    """
    root = tmp_path / "root"
    (root / "nix").mkdir(parents=True)
    (root / "nix" / "openwrt-tools.json").write_text(
        json.dumps(tools), encoding="utf-8"
    )
    (root / "upstream.lock").write_text(
        f"openwrt https://github.com/{OPENWRT}.git {openwrt} 0\n", encoding="utf-8"
    )
    for package, makefile in feed.items():
        (root / "feed" / "net" / package).mkdir(parents=True)
        (root / "feed" / "net" / package / "Makefile").write_text(
            makefile, encoding="utf-8"
        )
    github = tmp_path / "github"
    for name, tagged in tags.items():
        _tagged(github, name, tagged)
    curl = tmp_path / "tools" / "curl"
    curl.parent.mkdir()
    curl.write_text(CURL.format(npm=tmp_path / "npm"), encoding="utf-8")
    curl.chmod(0o755)
    return process.run(
        REPO_DIR / "scripts" / "pin-audit.sh",
        "--root",
        root,
        *args,
        env={
            **os.environ,
            **git.IDENTITY,
            "PATH": f"{curl.parent}{os.pathsep}{os.environ['PATH']}",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.{github.as_uri()}/.insteadOf",
            "GIT_CONFIG_VALUE_0": "https://github.com/",
        },
    )


def _rows(report: str) -> dict[str, list[str]]:
    """Key the report's rows by pin: the cells after the first."""
    rows = (line.strip("|").split(" | ") for line in report.splitlines())
    return {
        cells[0].strip(): [cell.strip() for cell in cells[1:]]
        for cells in rows
        if len(cells) == len(PIN_COLUMNS)
    }


@spec(CAPABILITY, "A weekly report of the other pins", "A pin behind upstream")
def test_a_pin_behind_upstream_is_reported(tmp_path: Path) -> None:
    report = _pin_audit(
        tmp_path,
        {
            # A release pin moves to releases alone; a pre-release to
            # either.
            "EHfive/einat-ebpf": {
                tag: {} for tag in ("v0.2.0", "v0.3.0-rc.1", "v0.2.1")
            },
            "daeuniverse/honk": {
                "v0.1.0-beta.7": {".github/ci/pins.env": HONK_PINS},
                "v0.1.0-beta.8": {},
            },
            "Zakkaus/doona": {"v0.1.0-rc.7": {"package.json": DOONA_PACKAGE}},
        },
    )
    rows = _rows(report)
    einat, state = rows["einat (EHfive/einat-ebpf)"][1:]
    assert einat == "`v0.2.1`"
    assert state.startswith("**behind**: tagged ")
    honk, state = rows["honk (daeuniverse/honk)"][1:]
    assert honk == "`v0.1.0-beta.8`"
    assert state.startswith("**behind**")
    assert rows["pnpm (doona)"] == [
        "`11.15.1`",
        "`11.15.1`",
        "current, as doona v0.1.0-rc.7's packageManager",
    ]


@spec(CAPABILITY, "A weekly report of the other pins", "A pin that follows honk's")
def test_a_pin_that_follows_honk_s_is_audited_against_it(tmp_path: Path) -> None:
    report = _pin_audit(
        tmp_path,
        {
            "daeuniverse/honk": {
                "v0.1.0-beta.7": {
                    ".github/ci/pins.env": HONK_PINS.replace("rc.7", "rc.6")
                }
            },
            # A newer doona is no reason to move: honk's pin is.
            "Zakkaus/doona": {
                "v0.1.0-rc.7": {"package.json": DOONA_PACKAGE},
                "v0.1.0-rc.8": {},
            },
        },
    )
    rows = _rows(report)
    assert rows["doona (Zakkaus/doona)"] == [
        "`0.1.0-rc.7`",
        "`0.1.0-rc.6`",
        "**differs** from honk v0.1.0-beta.7's DOONA_VERSION",
    ]
    # A repository that cannot be read fails nothing.
    assert rows["einat (EHfive/einat-ebpf)"][2].startswith("not read: ")


@spec(CAPABILITY, "A weekly report of the other pins", "A package of npm's")
def test_a_package_of_npm_s_is_audited_against_its_registry(tmp_path: Path) -> None:
    makefile = "".join(
        f"{variable}_VERSION:={version}\n"
        f"{variable}_FILE:={name}-$({variable}_VERSION).tgz\n"
        f"  URL:=https://registry.npmjs.org/@xterm/{name}/-/\n"
        for variable, name, version in (
            ("XTERM", "xterm", "6.0.0"),
            ("XTERM_FIT", "addon-fit", "0.11.0"),
            ("XTERM_WEB_LINKS", "addon-web-links", "0.12.0"),
        )
    )
    for name, version in (("xterm", "6.1.0"), ("addon-fit", "0.11.0")):
        package = tmp_path / "npm" / "@xterm" / name
        package.mkdir(parents=True)
        (package / "latest").write_text(
            json.dumps({"version": version}), encoding="utf-8"
        )
    rows = _rows(_pin_audit(tmp_path, {}, feed={"terminal": makefile}))
    assert rows["terminal (npm @xterm/xterm)"] == ["`6.0.0`", "`6.1.0`", "**behind**"]
    assert rows["terminal (npm @xterm/addon-fit)"][2] == "current"
    # A package that cannot be read fails nothing.
    assert rows["terminal (npm @xterm/addon-web-links)"][2].startswith("not read: ")


@spec(CAPABILITY, "A weekly report of the other pins", "A tool of OpenWrt's")
def test_a_tool_of_openwrt_s_is_audited_against_its_package(tmp_path: Path) -> None:
    fetched, other = "a" * 40, "b" * 40
    names = ("usign", "apk")
    _tagged(
        tmp_path / "github",
        OPENWRT,
        {
            "pinned": {
                f"package/system/{name}/Makefile": f"PKG_SOURCE_VERSION:={fetched}\n"
                for name in names
            }
        },
    )
    tools = {
        name: {"directory": f"package/system/{name}", "revision": revision}
        for name, revision in zip(names, (fetched, other), strict=True)
    }
    pinned = git.run(tmp_path / "github" / f"{OPENWRT}.git", "rev-parse", "HEAD")
    rows = _rows(_pin_audit(tmp_path, {}, tools=tools, openwrt=pinned))
    assert rows["usign (the host's)"] == [
        f"`{fetched}`",
        f"`{fetched}`",
        "current, as OpenWrt's package/system/usign",
    ]
    assert rows["apk (the host's)"] == [
        f"`{other}`",
        f"`{fetched}`",
        "**differs** from OpenWrt's package/system/apk",
    ]


# sing-box-dashboard's pins: a commit of its main branch, the commit of
# its submodule, and pnpm.
DASHBOARD = "SagerNet/sing-box-dashboard"
THEMES = "mbadolato/iTerm2-Color-Schemes"
SUBMODULE = "vendor/iterm2-color-schemes"


def _dashboard(tmp_path: Path, *, themes_pin: str | None = None) -> dict[str, str]:
    """Make stand-ins of the dashboard and its submodule; return a feed.

    The dashboard pins the first of its two commits, which names
    the submodule's commit and pnpm 12.28.0; the feed pins
    ``themes_pin``, or that same commit.
    """
    themes = tmp_path / "github" / f"{THEMES}.git"
    themes.mkdir(parents=True)
    git.run(themes, "init", "-q", "-b", "main")
    submodule = upstreams.commit(themes, "themes")
    dashboard = tmp_path / "github" / f"{DASHBOARD}.git"
    dashboard.mkdir(parents=True)
    git.run(dashboard, "init", "-q", "-b", "main")
    (dashboard / "package.json").write_text(
        '{"packageManager": "pnpm@12.28.0"}\n', encoding="utf-8"
    )
    git.run(dashboard, "add", "package.json")
    gitlink = f"160000,{submodule},{SUBMODULE}"
    git.run(dashboard, "update-index", "--add", "--cacheinfo", gitlink)
    pinned = upstreams.commit(dashboard, "pinned")
    upstreams.commit(dashboard, "newer")
    makefile = (
        f"PKG_SOURCE_VERSION:={pinned}\n"
        f"PKG_SOURCE_URL:=https://codeload.github.com/{DASHBOARD}"
        "/tar.gz/$(PKG_SOURCE_VERSION)?\n"
        "PNPM_VERSION:=12.28.0\n"
        f"THEMES_VERSION:={themes_pin or submodule}\n"
        f"  URL:=https://codeload.github.com/{THEMES}/tar.gz/$(THEMES_VERSION)?\n"
    )
    return {**PIN_FEED, "sing-box-dashboard": makefile}


@spec(CAPABILITY, "A weekly report of the other pins", "A pin to a commit")
def test_a_pin_to_a_commit_is_audited_against_its_branch_s_head(tmp_path: Path) -> None:
    feed = _dashboard(tmp_path)
    rows = _rows(_pin_audit(tmp_path, {}, feed=feed))
    head = git.run(tmp_path / "github" / f"{DASHBOARD}.git", "rev-parse", "HEAD")
    ours, theirs, state = rows[f"sing-box-dashboard ({DASHBOARD})"]
    assert ours != theirs == f"`{head}`"
    assert state.startswith("**behind**: committed ")
    assert rows["pnpm (sing-box-dashboard)"][2].startswith("current, as ")


@spec(CAPABILITY, "A weekly report of the other pins", "A pin that follows a submodule")
def test_a_pin_that_follows_a_submodule_is_audited_against_it(tmp_path: Path) -> None:
    other = "0" * 40
    rows = _rows(_pin_audit(tmp_path, {}, feed=_dashboard(tmp_path, themes_pin=other)))
    submodule = git.run(tmp_path / "github" / f"{THEMES}.git", "rev-parse", "HEAD")
    ours, theirs, state = rows[f"sing-box-dashboard ({THEMES})"]
    assert (ours, theirs) == (f"`{other}`", f"`{submodule}`")
    assert state.startswith(f"**differs** from {SUBMODULE} at sing-box-dashboard's ")


@spec(
    CAPABILITY,
    "A weekly report of the other pins",
    "The report in the bump's pull request",
)
@pytest.mark.parametrize("moved", [True, False], ids=["upstream moved", "no bump"])
def test_the_report_goes_below_the_pull_request_s_text(
    tmp_path: Path, *, moved: bool
) -> None:
    job = Workflow.load("bump").jobs["bump"]
    names = [step.get("name") for step in job.own_steps]
    assert (
        names.index("Bump upstream.lock")
        < names.index("Audit the other pins")
        < names.index("Open the pull request")
    )
    # The step as the runner runs it, with nix and just standing in:
    # just prints its arguments as the report.
    directory = tmp_path / "bin"
    directory.mkdir()
    stand_ins = {
        "nix": '#!/bin/sh\nwhile [ "$1" != -c ]; do shift; done\nshift\nexec "$@"\n',
        "just": '#!/bin/sh\necho "$@"\n',
    }
    for name, script in stand_ins.items():
        (directory / name).write_text(script, encoding="utf-8")
        (directory / name).chmod(0o755)
    runner = tmp_path / "runner"
    runner.mkdir()
    summary = runner / "summary.md"
    subprocess.run(
        ["bash", "-e", "-c", job.step("Audit the other pins")["run"]],
        check=True,
        env={
            **os.environ,
            "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}",
            "RUNNER_TEMP": str(runner),
            "GITHUB_STEP_SUMMARY": str(summary),
        },
    )
    text = runner / "pull-request.md"
    assert summary.read_text(encoding="utf-8") == f"pin-audit --into {text}\n"
    # The audit itself: the report below the text the bump wrote, and no
    # text of its own when the bump wrote none.
    written = "upstream: bump openwrt\n\nthe commits\n" if moved else ""
    text.write_text(written, encoding="utf-8")
    report = _pin_audit(tmp_path, {}, "--into", text)
    assert "## Pins outside upstream.lock" in report
    expected = f"{written}\n{report}" if moved else ""
    assert text.read_text(encoding="utf-8") == expected
