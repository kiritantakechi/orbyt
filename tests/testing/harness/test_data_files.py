"""testing/harness: every data file the tests read has one schema."""

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.boards import BOARDS_DIR, Description
from orbyt_tests.model.coverage import VerifiedElsewhere
from orbyt_tests.model.data import DataError, read_json, read_toml
from orbyt_tests.model.outputs import (
    EmulationSource,
    Manifest,
    Release,
    ToolchainRecord,
)
from orbyt_tests.model.repository import TESTS_DIR
from orbyt_tests.model.suites import SUITES, Suite
from orbyt_tests.model.undefined_behavior import Diagnostic, Review

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from pydantic import BaseModel

CAPABILITY = "testing/harness"
FIXTURES = TESTS_DIR / "fixtures"


def _break(entry: dict[str, object], breakage: str) -> str:
    """Break ``entry`` in place; return the field that is wrong now."""
    if breakage == "unknown field":
        entry["colour"] = "red"
        return "colour"
    field = next(key for key, value in entry.items() if isinstance(value, str))
    entry[field] = 1
    return field


@dataclass(frozen=True, slots=True)
class _JSONFile:
    """A JSON data file the tests read, and how.

    One document, or a list of entries.
    """

    path: Path
    read: Callable[[Path], BaseModel | list[BaseModel]]

    def break_into(self, copy: Path, breakage: str) -> str:
        """Write a copy of the file with ``breakage``.

        Return where its problem lies.
        """
        match self.read(self.path):
            case list() as entries:
                dumped = [entry.model_dump(mode="json") for entry in entries]
                where = f"[0]: {_break(dumped[0], breakage)}"
                copy.write_text(json.dumps(dumped), encoding="utf-8")
            case document:
                dumped = document.model_dump(mode="json")
                where = _break(dumped, breakage)
                copy.write_text(json.dumps(dumped), encoding="utf-8")
        return where


@dataclass(frozen=True, slots=True)
class _TOMLFile:
    """A TOML data file the tests read.

    The entries of one array of tables.
    """

    path: Path
    table: str
    model: type[BaseModel]

    def read(self, path: Path) -> list[BaseModel]:
        """Read ``path`` as this file is read."""
        return list(read_toml(path, self.table, self.model))

    def break_into(self, copy: Path, breakage: str) -> str:
        """Write a copy of the file, ``breakage`` in its first entry.

        Return where its problem lies.
        """
        text = self.path.read_text(encoding="utf-8")
        header = re.search(rf"^\[\[{self.table}\]\]\n", text, re.MULTILINE)
        assert header, self.path
        head, entry = text[: header.end()], text[header.end() :]
        if breakage == "unknown field":
            field, entry = "colour", f'colour = "red"\n{entry}'
        else:
            line = re.search(r'^(\w+) = ".*"$', entry, re.MULTILINE)
            assert line, self.path
            field = line.group(1)
            entry = f"{entry[: line.start()]}{field} = 1{entry[line.end() :]}"
        copy.write_text(head + entry, encoding="utf-8")
        return f"{self.table}[0]: {field}"


# Every schema-checked data file the tests read, using one real file or
# fixture of each kind.
DATA_FILES = frozendict(
    {
        "board description": _JSONFile(
            BOARDS_DIR / "r4s.json", lambda p: read_json(p, Description)
        ),
        "suites": _TOMLFile(SUITES, "suite", Suite),
        "verified elsewhere": _TOMLFile(
            TESTS_DIR / "verified-elsewhere.toml", "scenario", VerifiedElsewhere
        ),
        "reviewed warnings": _TOMLFile(
            TESTS_DIR / "reviewed-warnings.toml", "warning", Review
        ),
        "manifest": _JSONFile(
            FIXTURES / "manifest.json", lambda p: read_json(p, Manifest)
        ),
        "warnings report": _JSONFile(
            FIXTURES / "warnings.json", lambda p: list(read_json(p, list[Diagnostic]))
        ),
        "emulation source": _JSONFile(
            FIXTURES / "source.json", lambda p: read_json(p, EmulationSource)
        ),
        "toolchain record": _JSONFile(
            FIXTURES / "orbyt-toolchain.json", lambda p: read_json(p, ToolchainRecord)
        ),
        "release": _JSONFile(
            FIXTURES / "release.json", lambda p: read_json(p, Release)
        ),
    }
)


@spec(CAPABILITY, "One schema per data file", "Malformed data file")
@pytest.mark.parametrize("breakage", ["unknown field", "wrong type"])
@pytest.mark.parametrize("name", DATA_FILES)
def test_a_malformed_data_file_names_the_field(
    name: str, breakage: str, tmp_path: Path
) -> None:
    data = DATA_FILES[name]
    copy = tmp_path / data.path.name
    where = data.break_into(copy, breakage)
    with pytest.raises(DataError, match=re.escape(where)) as error:
        data.read(copy)
    problems = error.value.problems
    assert any(problem.startswith(f"{copy}: {where}: ") for problem in problems), (
        problems
    )
