"""forbidden-patterns: what the build and the device never do.

A build step runs and applies nothing it downloads, and edits no
upstream file in place: a change to upstream is a patch, in
``patches/``. The device's code, which is the feed's packages, the
image's files and config-push's device side, handles structured data in
ucode, and names no path of the package manager OpenWrt left behind.
"""

import re
from dataclasses import dataclass

from orbyt_tests.model.repository import REPO_DIR, repository_files

BUILD = ("scripts", ".github", "justfile")
DEVICE = ("feed", "files", "scripts/config-push.d")


@dataclass(frozen=True, slots=True)
class Rule:
    """What no line of the files below ``places`` may match, and why."""

    places: tuple[str, ...]
    pattern: re.Pattern[str]
    why: str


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
)


def problems() -> list[str]:
    """Return each line that a rule forbids."""
    return [
        f"{name}:{number}: {rule.why}"
        for rule in RULES
        for name in repository_files(*rule.places)
        for number, line in enumerate(
            (REPO_DIR / name)
            .read_text(encoding="utf-8", errors="replace")
            .splitlines(),
            start=1,
        )
        if rule.pattern.search(line)
    ]
