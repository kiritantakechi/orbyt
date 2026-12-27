"""Command-line option extraction for CLI stand-ins."""

import itertools
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence


def option(args: Sequence[str], name: str) -> str | None:
    """Return the value following ``name`` in ``args``, if present."""
    return next(
        (value for flag, value in itertools.pairwise(args) if flag == name), None
    )
