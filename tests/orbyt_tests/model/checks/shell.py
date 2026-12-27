"""The repository's shell scripts, as the static checks parse them.

Covers ``scripts/*.sh`` and the domain library modules under
``scripts/lib/*.sh``. ``shfmt`` formats every function with ``name() {``
or ``name() (`` on its own line and the closing bracket alone.
"""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.model.repository import SCRIPTS_DIR

if TYPE_CHECKING:
    from pathlib import Path

LIBRARY_DIR = SCRIPTS_DIR / "lib"
# A function with the comment above it.
FUNCTION = re.compile(
    r"(?P<comment>(?:^#[^\n]*\n)*)^(?P<name>[a-z_][a-z0-9_]*)\(\) [({]\n"
    r"(?P<body>.*?)^[)}]$",
    re.MULTILINE | re.DOTALL,
)
COMMENT = re.compile(r"(^|\s)#.*$", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class Function:
    """A shell function: the comment above it, and its code."""

    name: str
    comment: str
    body: str


def scripts() -> list[Path]:
    """Return the scripts."""
    return sorted(SCRIPTS_DIR.glob("*.sh"))


def library() -> list[Path]:
    """Return the library's modules."""
    return sorted(LIBRARY_DIR.glob("*.sh"))


def code(text: str) -> str:
    """Return the shell code ``text`` without its comments."""
    return COMMENT.sub(r"\1", text)


def functions(text: str) -> list[Function]:
    """Return the functions that ``text`` defines, in its order."""
    return [
        Function(str(match["name"]), str(match["comment"]), code(match["body"]))
        for match in FUNCTION.finditer(text)
    ]
