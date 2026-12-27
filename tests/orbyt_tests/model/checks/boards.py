"""board-schema: validate every board description against the schema.

The descriptions live under ``boards/*.json`` and validate against
``orbyt_tests.model.boards``.
"""

from typing import TYPE_CHECKING

from orbyt_tests.model.boards import BOARDS_DIR, load
from orbyt_tests.model.data import DataError

if TYPE_CHECKING:
    from pathlib import Path


def problems(directory: Path = BOARDS_DIR) -> list[str]:
    """Return what the descriptions of ``directory`` get wrong.

    Each problem names its board and field.
    """
    descriptions = sorted(directory.glob("*.json"))
    if not descriptions:
        return [f"{directory}: no board descriptions"]
    found: list[str] = []
    for description in descriptions:
        try:
            load(description.stem, directory)
        except DataError as error:
            found += error.problems
    return found
