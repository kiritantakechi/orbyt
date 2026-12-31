"""paths: every file of the repository that a document names is there.

The documents are the README, those of ``docs/``, the specs and the
register of what verifies a scenario without a test. They name a file
from the repository's root, a module of ``tests/`` from its layer's or
its domain's directory as well, and a workflow by its name alone; ``*``,
``<name>`` and ``{a,b}`` stand for any text. The reviews of
``docs/supply-chain`` are left out: the files they name are their
upstreams'.
"""

import re
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from orbyt_tests.model.repository import REPO_DIR, repository_files

if TYPE_CHECKING:
    from collections.abc import Collection

DOCUMENTS = (
    "README.md",
    "docs/*.md",
    ":!docs/supply-chain",
    "openspec/specs",
    "tests/verified-elsewhere.toml",
)
MENTION = re.compile(
    r"(?<![\w./*<>{}$~@-])(?:[\w.-]+/[\w./*<>{},-]+|[\w-]+\.yml\b)(?<![.,])"
)
ANY = re.compile(r"<[^>]*>|\{[^}]*\}")
# What the documents name in the same way and the repository does not
# hold: files of its upstreams, and what a test run writes.
ELSEWHERE = frozenset(
    {
        ".github/ci/pins.env",
        "build/i18n-scan.pl",
        "config/Config-kernel.in",
        "crates/honk-ebpf/rust-toolchain.toml",
        "scripts/feeds",
        "scripts/get_source_date_epoch.sh",
        "scripts/kconfig/Makefile",
        "tests/.reports/emulation.xml",
    }
)
SELF = "tests/orbyt_tests/model/checks/paths.py"


def _is_named(pattern: str, paths: Collection[str]) -> bool:
    """Return whether ``pattern`` stands for one of ``paths``."""
    return pattern in paths or any(fnmatchcase(path, pattern) for path in paths)


def _pattern(mention: str, tops: Collection[str]) -> str | None:
    """Return the path that ``mention`` stands for, if one of ours.

    ``tops`` are the directories at the repository's root.
    """
    top, separator, _ = mention.partition("/")
    if not separator:
        return f".github/*{mention}"
    if top in tops:
        return mention
    return f"tests/*{mention}" if mention.endswith(".py") else None


def problems() -> list[str]:
    """Return missing document paths and stale ``ELSEWHERE`` entries."""
    files = set(repository_files())
    held = files | {
        str(above) for name in files for above in PurePosixPath(name).parents
    }
    tops = {name.partition("/")[0] for name in files if "/" in name}
    missing: list[str] = []
    unused = set(ELSEWHERE)
    for document in repository_files(*DOCUMENTS):
        lines = (REPO_DIR / document).read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            for mention in MENTION.findall(line):
                named = ANY.sub("*", mention.rstrip("/"))
                pattern = _pattern(named, tops)
                path = pattern or named
                if _is_named(path, held):
                    continue
                unused -= {entry for entry in unused if _is_named(path, {entry})}
                if pattern is not None and not _is_named(pattern, ELSEWHERE):
                    missing.append(
                        f"{document}:{number}: {mention} is not in the repository"
                    )
    return missing + [
        f"{SELF}: {entry} in ELSEWHERE is not named in any document"
        for entry in sorted(unused)
    ]
