"""skeleton: every script has the same shape, and says what it is.

A script opens with its name and purpose, its usage and the line that
loads the shell library's core (r4s-build-foundation D12); it loads the
modules beyond core on the next line, once; and one recipe of the
justfile runs it, by its name. A library module opens with its name,
purpose and usage. A comment that starts with a function's name
introduces the function. An init script opens with its name and purpose,
and sets what rpcd reads where rpcd reads it.
"""

import re

from orbyt_tests.model import process
from orbyt_tests.model.checks import shell
from orbyt_tests.model.repository import REPO_DIR, repository_files

BODY = 'set -eu\n. "$(dirname -- "$0")/lib/core.sh"\n'
RC_SHEBANG = "#!/bin/sh /etc/rc.common\n"
RC_SETTING = re.compile(r"(START|STOP|USE_PROCD)=")
RC_ORDERS = (["START", "USE_PROCD"], ["START", "STOP", "USE_PROCD"])
# rpcd's list of services reads an init script's settings from its first
# lines alone (rc.c), as many as this.
RC_LINES = 11


def _module(name: str, text: str, *, executable: bool) -> list[str]:
    """Return what the library module ``name`` lacks of the shape."""
    found = []
    if executable:
        found.append("a sourced library module must not be executable")
    if not re.match(rf"# {name}: .*\n(#.*\n){{0,2}}# Usage: ", text):
        found.append(f"header must be '# {name}: <purpose>' and '# Usage: ...'")
    return found


def _script(name: str, text: str, *, executable: bool) -> list[str]:
    """Return what the script ``name`` lacks of the shape."""
    found = []
    if not executable:
        found.append("not executable")
    if not re.match(rf"#!/bin/sh\n# {name}: .*\.\n# Usage: scripts/{name}\.sh\b", text):
        found.append(
            f"header must be '#!/bin/sh', '# {name}: <purpose>.'"
            f" and '# Usage: scripts/{name}.sh ...'"
        )
    body = re.sub(r"^#.*\n", "", text, flags=re.MULTILINE)
    if not body.startswith(BODY):
        found.append(f"the body must start with:\n{BODY.rstrip()}")
    if re.search(
        r"^\s*use ", re.sub(r"\Ause .*\n", "", body.removeprefix(BODY)), re.MULTILINE
    ):
        found.append(
            "the modules beyond core are loaded with one 'use' line after core's"
        )
    return found


def _functions(text: str) -> list[str]:
    """Return the functions of ``text`` that no comment introduces."""
    return [
        f"{function.name}() needs a comment above it that starts"
        f" '# {function.name}', its arguments and what it does"
        for function in shell.functions(text)
        if not re.match(rf"# {function.name}[\s:]", function.comment)
    ]


def _init_script(name: str, text: str) -> list[str]:
    """Return what the init script ``name`` lacks of the shape."""
    found = []
    lines = text.splitlines()
    if not lines[1].startswith(f"# {name}: "):
        found.append(f"line 2 must be '# {name}: <purpose>'")
    settings = [
        (str(match[1]), number)
        for number, line in enumerate(lines, start=1)
        if (match := RC_SETTING.match(line))
    ]
    names = [setting for setting, _ in settings]
    if names not in RC_ORDERS:
        found.append(
            f"sets {' '.join(names) or 'nothing'}, not START, STOP if it stops,"
            " and USE_PROCD in that order"
        )
    late = [setting for setting, number in settings if number > RC_LINES]
    if late:
        found.append(
            f"sets {' '.join(late)} past line {RC_LINES}, where rpcd no longer reads"
        )
    return found


def _recipes() -> list[str]:
    """Return each script without a recipe and recipe without a script.

    The recipe ``default`` lists the others.
    """
    justfile = REPO_DIR / "justfile"
    recipes = set(process.run("just", "--justfile", justfile, "--summary").split())
    names = {path.stem for path in shell.scripts()}
    return [
        f"scripts/{name}.sh: no just recipe named {name}"
        for name in sorted(names - recipes)
    ] + [
        f"justfile: recipe {recipe} has no script scripts/{recipe}.sh"
        for recipe in sorted(recipes - names - {"default"})
    ]


def problems() -> list[str]:
    """Return what the scripts, modules and init scripts lack."""
    found = _recipes()
    for paths, shape in ((shell.library(), _module), (shell.scripts(), _script)):
        for path in paths:
            text = path.read_text(encoding="utf-8")
            executable = path.stat().st_mode & 0o111 != 0
            lacks = shape(path.stem, text, executable=executable) + _functions(text)
            found += [f"{path.relative_to(REPO_DIR)}: {lack}" for lack in lacks]
    for name in repository_files("feed", "files"):
        path = REPO_DIR / name
        text = path.read_text(encoding="utf-8", errors="replace")
        if text.startswith(RC_SHEBANG):
            # A package of upstream's form keeps its init script as
            # <package>/files/init.
            service = path.parents[1].name if path.name == "init" else path.name
            found += [f"{name}: {lack}" for lack in _init_script(service, text)]
    return found
