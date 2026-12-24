"""The command line a stand-in is called with, read as its tool does."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence


def option(args: Sequence[str], name: str) -> str | None:
    """Return the value ``args`` give the option ``name``, if any."""
    return args[args.index(name) + 1] if name in args else None
