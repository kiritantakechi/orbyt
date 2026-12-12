# Proposal

## Why

The tests' Python follows the 3.15 style standard (python-style), but four things have drifted from it since 2026-11-23:

- **Text I/O.** 261 calls read or write text, or run a process as text, with the default encoding, and about 60 name it; ten files mix both. Under `-X warn_default_encoding` the unit tests alone warned 251 times, at 66 places.
- **grpcio.** labgrid's coordinator client is its only user, and the tests run no coordinator. It ships no free-threaded wheel, so every new lock builds it from source, for about 17 minutes, and turns the GIL back on if it is ever imported.
- **Pins.** ruff is at 0.17.6 (0.17.7 is out) and ty at 1.0.0 (1.4.0). A lock takes any release the moment it appears.
- **pytest.** It is strict through three separate switches, which miss parametrization ids, and it loads tach's plugin, which runs git at every start for a feature no suite uses.

## What Changes

- Every text I/O of the tests names `encoding="utf-8"`; a process read as text takes `encoding` instead of `text=True`. The tests' Python warns where a call does not (`PYTHONWARNDEFAULTENCODING`, set with the tests' environment), and pytest turns that warning into an error in the tests' own modules, never in a dependency's.
- grpcio and grpcio-reflection stay out of the lock (`exclude-dependencies`).
- ruff 0.17.7 and ty 1.4.0, ty's two new name checks for Enum and NamedTuple; `uv lock` takes no release younger than a week, but the tools pinned with `==`.
- pytest's `strict = true`; it loads the plugins the tests name and no other, so neither labgrid's nor tach's.
- The modules' constant mappings, sets and lists are `frozendict`, `frozenset` and tuples; every dataclass has slots.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality/code-standards`: a new requirement, "Text I/O names its encoding"; "Python on the free-threaded interpreter" names tach among the pinned tools and the week every other dependency waits.

## Impact

- `tests/`: `pyproject.toml`, `uv.lock`, `pytest.toml`, `ty.toml`, 53 modules for their encodings (261 calls), 27 for their constants, 6 dataclasses; a quality test for the encoding rule.
- `scripts/lib/core.sh`: `use_tests_venv` exports `PYTHONWARNDEFAULTENCODING=1`.
- `docs/conventions.md`: the encoding rule under the test harness, and immutable constants and slotted records under a module's order.
- CI: the first check on the new lock builds only tach from source, no longer grpcio.
