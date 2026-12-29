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

from orbyt_tests.model.repository import REPO_DIR, repository_files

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


def _pattern(mention: str, tops: set[str]) -> str | None:
    """Return the path that ``mention`` names, if one of ours.

    ``tops`` are the directories at the repository's root.
    """
    path = ANY.sub("*", mention.rstrip("/"))
    top, separator, _ = path.partition("/")
    if not separator:
        return f".github/*{path}"
    if top in tops:
        return path
    return f"tests/*{path}" if path.endswith(".py") else None


def problems() -> list[str]:
    """Return missing document paths and stale ``ELSEWHERE`` entries."""
    files = set(repository_files())
    in_repo = files | {
        str(above) for name in files for above in PurePosixPath(name).parents
    }
    tops = {name.partition("/")[0] for name in files if "/" in name}
    missing: list[str] = []
    used: set[str] = set()
    for document in repository_files(*DOCUMENTS):
        lines = (REPO_DIR / document).read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            for mention in MENTION.findall(line):
                raw = ANY.sub("*", mention.rstrip("/"))
                pattern = _pattern(mention, tops)
                for candidate in (raw, pattern):
                    if (
                        candidate is not None
                        and candidate not in in_repo
                        and not any(fnmatchcase(path, candidate) for path in in_repo)
                    ):
                        used |= {
                            entry
                            for entry in ELSEWHERE
                            if entry == candidate or fnmatchcase(entry, candidate)
                        }
                if (
                    pattern is not None
                    and pattern not in in_repo
                    and not any(fnmatchcase(path, pattern) for path in in_repo)
                    and pattern not in ELSEWHERE
                    and not any(fnmatchcase(path, pattern) for path in ELSEWHERE)
                ):
                    missing.append(
                        f"{document}:{number}: {mention} is not in the repository"
                    )
    missing.extend(
        f"{SELF}: {entry} in ELSEWHERE is not named in any document"
        for entry in sorted(ELSEWHERE - used)
    )
    return missing
