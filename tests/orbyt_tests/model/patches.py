"""The patch files of the repository and their upstream status.

See docs/patches.md.
"""

import itertools
import re
from typing import TYPE_CHECKING

from orbyt_tests.model.repository import REPO_DIR, repository_files

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

DOC = REPO_DIR / "docs" / "patches.md"
# OpenEmbedded's vocabulary (docs/patches.md).
STATUS = re.compile(r"Pending|Submitted \[.+\]|Backport \[.+\]|Inappropriate \[.+\]")
MEANT_FOR_UPSTREAM = ("Pending", "Submitted")
TRAILER = re.compile(r"^([A-Za-z][A-Za-z0-9-]*): (.+)$")

# The sections of a write-up, in their order; the third has a plural
# form for a patch that adds several (docs/patches.md).
SECTIONS = (
    ("Problem",),
    ("Why it matters here",),
    ("What the patch does", "What the patches do"),
    ("Verification log",),
)
# Numbered patch series under patches/, each required to be contiguous
# from 0001 with no gaps.
PATCH_SERIES = (
    "patches/openwrt/",
    "patches/packages/",
    "patches/luci/",
    "patches/qemu/",
    "patches/pebble/",
)
SERIES_ENTRY = re.compile(r"^(?P<number>\d{4})-[^/]+\.patch$")
# Where a write-up's patch lives, in the order of the documentation's
# groups.
GROUPS = (
    *PATCH_SERIES,
    "feed/",
    "docs/upstream/",
)

# The series that go to OpenWrt's repositories, whose commit checks hold
# a subject to 60 characters and a line of the message to 75, trailers
# aside (docs/patches.md).
OPENWRT_SERIES = (
    "patches/openwrt/",
    "patches/packages/",
    "patches/luci/",
)
SUBJECT_LIMIT = 60
LINE_LIMIT = 75
# A package patch that a series patch adds, and its lines.
ADDED_PATCH = re.compile(
    r"(?m)^diff --git a/\S+ b/(?P<path>\S+/patches[^/\s]*/[^/\s]+\.patch)\n"
    r"new file mode \d+\n(?:index \S+\n)?--- /dev/null\n\+\+\+ b/\S+\n"
    r"@@ [^\n]*\n(?P<lines>(?:\+[^\n]*\n)*)"
)
# The git-am header of a package patch, as make package/<name>/refresh
# keeps it.
HEADER = ("From: ", "Date: ", "Subject: ")


def upstream_status(text: str) -> str | None:
    """Return the Upstream-Status trailer of a patch's text, or None.

    A git format-patch file carries it at the end of its message, before
    the ``---`` line; a plain diff in its header, before the diff
    itself.
    """
    if text.startswith("From ") and "\n---\n" in text:
        message = text.split("\n---\n", 1)[0]
        part = message.rstrip("\n").split("\n\n")[-1]
    else:
        part = re.split(r"(?m)^(?:diff |--- |Index: )", text, maxsplit=1)[0]
    found: list[str] = [
        match.group(2)
        for line in part.splitlines()
        if (match := TRAILER.match(line)) and match.group(1) == "Upstream-Status"
    ]
    return found[-1] if found else None


def write_ups(doc: str) -> dict[str, str]:
    """Return the write-ups of the patch documentation.

    Each write-up maps its title to the patch file it names.
    """
    section = doc.split("\n## Patches meant for upstream\n", 1)[-1]
    found: dict[str, str] = {}
    for block in re.split(r"(?m)^### ", section)[1:]:
        title, _, body = block.partition("\n")
        named = re.search(r"(?m)^Patch: `([^`]+)`", body)
        found[title.strip()] = named.group(1) if named else ""
    return found


def unstated(patches: Mapping[str, str | None]) -> list[str]:
    """Return the patches without a status in the vocabulary."""
    return [
        path
        for path, status in patches.items()
        if status is None or not STATUS.fullmatch(status)
    ]


def without_write_up(
    patches: Mapping[str, str | None], titles: Mapping[str, str]
) -> list[str]:
    """Return the patches meant for upstream that no write-up names."""
    named = set(titles.values())
    return [
        path
        for path, status in patches.items()
        if status is not None
        and status.split(" ")[0] in MEANT_FOR_UPSTREAM
        and path not in named
    ]


def without_patch(
    patches: Mapping[str, str | None], titles: Mapping[str, str]
) -> list[str]:
    """Return the write-ups that name no patch meant for upstream."""
    return [
        title
        for title, path in titles.items()
        if (patches.get(path) or "").split(" ")[0] not in MEANT_FOR_UPSTREAM
    ]


def noncontiguous(paths: Iterable[str]) -> list[str]:
    """Return series patches that are misnumbered or leave a gap."""
    ordered = sorted(paths)
    problems: list[str] = []
    for series in PATCH_SERIES:
        entries = [path for path in ordered if path.startswith(series)]
        for expected, path in enumerate(entries, start=1):
            match = SERIES_ENTRY.match(path.removeprefix(series))
            if match is None:
                problems.append(f"{path}: expected {expected:04d}-<name>.patch")
            elif int(match["number"]) != expected:
                problems.append(
                    f"{path}: expected {expected:04d}, got {match['number']}"
                )
    return problems


def repository_patches() -> dict[str, str | None]:
    """Return every patch file of the repository and its status."""
    return {
        path: upstream_status((REPO_DIR / path).read_text(encoding="utf-8"))
        for path in sorted(repository_files("*.patch", "*.diff"))
    }


def misshapen(doc: str) -> list[str]:
    """Return what departs from the write-ups' shape.

    That is a write-up without one of its sections, or with them out of
    order, each named by its patch; and write-ups out of the order of
    their patches' groups and files.
    """
    problems: list[str] = []
    order: list[str] = []
    section = doc.split("\n## Patches meant for upstream\n", 1)[-1]
    for block in re.split(r"(?m)^### ", section)[1:]:
        body = re.split(r"(?m)^## ", block)[0]
        named = re.search(r"(?m)^Patch: `([^`]+)`", body)
        patch = named.group(1) if named else block.partition("\n")[0]
        order.append(patch)
        reached = 0
        for labels in SECTIONS:
            starts = [
                found.start()
                for label in labels
                if (found := re.search(rf"(?m)^{re.escape(label)}:( |$)", body))
            ]
            if not starts:
                problems.append(f"{patch}: no {labels[0]}")
            elif min(starts) < reached:
                problems.append(f"{patch}: {labels[0]} out of order")
            else:
                reached = min(starts)

    def place(patch: str) -> tuple[int, str]:
        group = next(
            (i for i, g in enumerate(GROUPS) if patch.startswith(g)), len(GROUPS)
        )
        return group, patch

    problems += [
        f"{before} before {after}"
        for before, after in itertools.pairwise(order)
        if place(before) > place(after)
    ]
    return problems


def message(text: str) -> tuple[str, list[str]]:
    """Return a format-patch file's subject and its message's lines."""
    head = text.split("\n---\n", 1)[0]
    headers, _, body = head.partition("\n\n")
    lines = headers.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Subject: "))
    subject = " ".join(
        line.strip()
        for line in itertools.takewhile(
            lambda line: line == lines[start] or line.startswith(" "),
            lines[start:],
        )
    )
    subject = re.sub(r"^Subject: (?:\[PATCH[^]]*\] )?", "", subject)
    return subject, body.splitlines()


def overlong(texts: Mapping[str, str]) -> list[str]:
    """Return what passes OpenWrt's limits in the series that go there.

    That is a subject longer than 60 characters, and a line of the
    message longer than 75 that is not a trailer, each named by its
    patch. A backport keeps upstream's subject and message.
    """
    problems: list[str] = []
    for path, text in texts.items():
        status = upstream_status(text) or ""
        if not path.startswith(OPENWRT_SERIES) or status.startswith("Backport"):
            continue
        subject, lines = message(text)
        if len(subject) > SUBJECT_LIMIT:
            problems.append(f"{path}: a subject of {len(subject)} characters")
        problems.extend(
            f"{path}: a line of {len(line)} characters"
            for line in lines
            if len(line) > LINE_LIMIT and not TRAILER.match(line)
        )
    return problems


def unrefreshed(texts: Mapping[str, str]) -> list[str]:
    """Return the package patches not in OpenWrt's refresh form.

    That is a package patch a series patch adds without its From, Date
    or Subject header, or with git's own lines (``diff --git``,
    ``index``), each named by its series patch and its own path.
    """
    problems: list[str] = []
    for path, text in texts.items():
        for added in ADDED_PATCH.finditer(text):
            lines = [line[1:] for line in added["lines"].splitlines()]
            missing = [
                header.rstrip(": ")
                for header in HEADER
                if not any(line.startswith(header) for line in lines)
            ]
            git_lines = [
                line for line in lines if line.startswith(("diff --git ", "index "))
            ]
            if missing or git_lines:
                problems.append(f"{path}: {added['path']}")
    return problems


def patch_texts() -> dict[str, str]:
    """Return the text of every patch file of the repository."""
    return {
        path: (REPO_DIR / path).read_text(encoding="utf-8")
        for path in sorted(repository_files("*.patch", "*.diff"))
    }
