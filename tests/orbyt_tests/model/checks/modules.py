"""modules: scripts load what they call; no library function is dead.

The shell library is modules by domain (``scripts/lib/*.sh``,
module-boundaries D1). A script loads core by path and the other modules
by name, with ``use``; a module loads the modules it depends on with its
own ``use``. A problem (D4) is

* a call of a library function that the modules a script or a module
  loads, directly or through theirs, do not provide;
* a library function that no script, other module, test, workflow or
  recipe calls.

It names the file and the function. A call is the function's name as a
word outside comments; every library function has a name of its own.
"""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.model.checks import shell
from orbyt_tests.model.repository import REPO_DIR, repository_files

if TYPE_CHECKING:
    from pathlib import Path

CORE = "core"
USE = re.compile(r"^\s*use ([a-z ]+)$", re.MULTILINE)
WORD = re.compile(r"\b[a-z_][a-z0-9_]*\b")
# What calls library functions beside the scripts and the modules.
CALLERS = ("tests/*.py", ".github/workflows", "justfile")


@dataclass(frozen=True, slots=True)
class Source:
    """A script or a library module: what it defines, loads and says."""

    path: Path
    functions: frozenset[str]
    uses: frozenset[str]
    words: tuple[str, ...]

    @property
    def name(self) -> str:
        """The source's name among the problems: its path."""
        return self.path.relative_to(REPO_DIR).as_posix()


def _read(path: Path) -> Source:
    """Return the script or module of ``path``."""
    text = path.read_text(encoding="utf-8")
    code = shell.code(text)
    return Source(
        path,
        frozenset(function.name for function in shell.functions(text)),
        frozenset(name for line in USE.findall(code) for name in line.split()),
        tuple(WORD.findall(code)),
    )


def _loaded(modules: dict[str, Source], names: frozenset[str]) -> set[str]:
    """Return ``names`` and every module they load, transitively."""
    loaded: set[str] = set()
    todo = [*names]
    while todo:
        name = todo.pop()
        if name not in loaded and name in modules:
            loaded.add(name)
            todo += modules[name].uses
    return loaded


def _missing_loads(source: Source, modules: dict[str, Source]) -> list[str]:
    """Return what ``source`` calls and does not load."""
    owners = {
        function: module
        for module, provider in modules.items()
        for function in provider.functions
    }
    own = {module for module, provider in modules.items() if provider == source}
    provided = _loaded(modules, source.uses | {CORE} | own)
    return [
        f"{source.name}: use names no module {name}"
        for name in sorted(source.uses - modules.keys())
    ] + [
        f"{source.name}: calls {function} without loading {owners[function]}"
        for function in sorted(owners.keys() & source.words)
        if owners[function] not in provided
    ]


def _dead_functions(
    module: Source, sources: list[Source], elsewhere: set[str]
) -> list[str]:
    """Return the functions of ``module`` that nothing calls.

    ``elsewhere`` is the words of what calls them beside ``sources``.
    Its own module calls a function when its name appears there beyond
    its definition.
    """
    called = elsewhere.union(*(s.words for s in sources if s != module))
    return [
        f"{module.name}: nothing calls {function}"
        for function in sorted(module.functions - called)
        if module.words.count(function) == 1
    ]


def problems() -> list[str]:
    """Return the calls without their load, and the dead functions."""
    modules = {path.stem: _read(path) for path in shell.library()}
    sources = [*map(_read, shell.scripts()), *modules.values()]
    elsewhere = {
        word
        for name in repository_files(*CALLERS)
        for word in WORD.findall((REPO_DIR / name).read_text(encoding="utf-8"))
    }
    return [
        problem for source in sources for problem in _missing_loads(source, modules)
    ] + [
        problem
        for module in modules.values()
        for problem in _dead_functions(module, sources, elsewhere)
    ]
