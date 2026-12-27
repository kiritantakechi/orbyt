"""forbidden-patterns: disallowed constructs across the repository.

Build steps must not execute or apply downloaded content or edit
upstream files in place; upstream modifications live as patch files in
``patches/``. Device code (feed packages, image files and config-push's
device side) parses structured data in ucode without ``jsonfilter``,
``jshn`` or ``/etc/opkg``. Repository files outside
``openspec/changes/archive/`` state invariants directly rather than
citing historical ``<change> Dn`` decision numbers.
"""

import re
from dataclasses import dataclass

from orbyt_tests.model.repository import REPO_DIR, repository_files

BUILD = ("scripts", ".github", "justfile")
DEVICE = ("feed", "files", "scripts/config-push.d")
REPO = (
    ".",
    ":!patches",
    ":!docs/upstream",
    ":!.agents",
    ":!.claude",
    ":!openspec/changes/archive",
)
OUTSIDE_CHANGES = (*REPO, ":!openspec/changes")


@dataclass(frozen=True, slots=True)
class Rule:
    """A forbidden pattern over ``places``, with the reason it fails."""

    places: tuple[str, ...]
    pattern: re.Pattern[str]
    why: str
    multiline: bool = False


RULES = (
    Rule(
        DEVICE,
        re.compile(r"\bjsonfilter\b|(^|[;&|\s])(\.|source)\s+\S*jshn\.sh|/etc/opkg\b"),
        "device code handles structured data in ucode:"
        " no jsonfilter, jshn or /etc/opkg",
    ),
    Rule(
        BUILD,
        re.compile(
            r"(curl|wget)[^|]*\|\s*(sudo\s+)?(sh|bash|zsh|patch|git\s+(am|apply))\b"
        ),
        "remote content piped into a shell or patch tool",
    ),
    Rule(
        BUILD,
        re.compile(r"(bash|sh)\s+<\((curl|wget)"),
        "remote script executed via process substitution",
    ),
    Rule(
        BUILD,
        re.compile(r"\bsed\s+(-[a-zA-Z]*i|--in-place)"),
        "in-place sed edit; change upstream files with patches instead",
    ),
    Rule(
        REPO,
        re.compile(
            r"(?<![\w/.-])`?[a-z][a-z0-9]*(?:-[a-z0-9]+)+`?"
            r"(?:[ \t]+|\n[ \t]*(?:(?:#|//+|/\*+|\*)[ \t]*)?)"
            r"D[1-9]\d?\b"
        ),
        "historical change decision citation; state the invariant directly",
        multiline=True,
    ),
    Rule(
        OUTSIDE_CHANGES,
        re.compile(
            r"\(\s*(?:[a-z][a-z0-9]*\s+)?D[1-9]\d?"
            r"(?:\s*(?:,|;|and|to)\s*D[1-9]\d?)*\s*\)"
        ),
        "historical decision citation; state the invariant directly",
    ),
)


def _matching_lines(rule: Rule, text: str) -> list[int]:
    """Return sorted 1-based line numbers in ``text`` for ``rule``."""
    if not rule.multiline:
        return [
            number
            for number, line in enumerate(text.splitlines(), start=1)
            if rule.pattern.search(line)
        ]
    return sorted(
        {
            text.count("\n", 0, match.start()) + 1
            for match in rule.pattern.finditer(text)
        }
    )


def problems() -> list[str]:
    """Return each location that violates a forbidden-pattern rule."""
    return [
        f"{name}:{number}: {rule.why}"
        for rule in RULES
        for name in repository_files(*rule.places)
        for number in _matching_lines(
            rule, (REPO_DIR / name).read_text(encoding="utf-8", errors="replace")
        )
    ]
