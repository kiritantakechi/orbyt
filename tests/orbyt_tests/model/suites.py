"""The system tests' suites, as tests/suites.toml describes them.

A suite is what one job of CI, or one ``just suite``, runs against a
board's build (clear-structure D3); scripts/lib/suites.sh reads the same
file.
"""

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field

from orbyt_tests.model.data import read_toml
from orbyt_tests.model.repository import TESTS_DIR

if TYPE_CHECKING:
    from pathlib import Path

SUITES = TESTS_DIR / "suites.toml"


class Suite(BaseModel):
    """One suite."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    name: str = Field(pattern=r"^[a-z][a-z-]*[a-z]$")
    # The test modules, or directories of them, relative to tests/.
    tests: list[str] = Field(min_length=1)
    # The proxy's backend it runs against.
    backend: Literal["sing-box", "honk"] = "sing-box"
    # What the emulator boots in place of the build under test: the
    # latest stable release, which the upgrade drill starts from.
    base: Literal["release"] | None = None

    @property
    def modules(self) -> list[Path]:
        """The test modules it runs, relative to tests/."""
        return [
            module.relative_to(TESTS_DIR)
            for path in map(TESTS_DIR.joinpath, self.tests)
            for module in (sorted(path.rglob("test_*.py")) if path.is_dir() else [path])
        ]


def load_suites() -> list[Suite]:
    """Return every suite, in the file's order."""
    return read_toml(SUITES, "suite", Suite)
