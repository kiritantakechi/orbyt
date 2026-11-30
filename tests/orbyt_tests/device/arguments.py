"""The arguments the router's programs are run with.

A secret a program takes must not be among its arguments, which every
local process can read: a test reads the command line of every process
that runs at a moment it chooses, or has a program record its arguments
while the router does what the test asks, and reads them after.
"""

from contextlib import contextmanager
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from orbyt_tests.device.paths import scratch

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.device.router import Router

# Every process's command line, one a line.
COMMAND_LINES = (
    "for cmdline in /proc/[0-9]*/cmdline; do tr '\\0' ' ' <$cmdline; echo; done"
    " 2>/dev/null"
)


def command_lines(router: Router) -> str:
    """Return the command line of every process now, one a line."""
    return router.run(COMMAND_LINES)


@contextmanager
def recorded(router: Router, program: str, arguments: str) -> Generator[None]:
    """Have every run of ``program`` record its arguments meanwhile.

    The arguments go to ``arguments``, a line for each run.

    A wrapper in the program's place records the arguments, then runs
    the program with the same standard input: a binary of its own
    (curl) moved aside meanwhile, or the binary a link leads to, run
    under the link's name, which a binary that acts by its name needs
    (BusyBox's applets).
    """
    name = PurePosixPath(program).name
    real = scratch(f"orbyt-test-{name}")
    router.run(
        f"mkdir -p {real}"
        f" && if [ -L {program} ]; then readlink {program} >{real}/link"
        f" && ln -sf $(readlink -f {program}) {real}/{name};"
        f" else mv {program} {real}/{name}; fi"
        f" && cat >{real}/wrapper <<'EOF'\n"
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >>{arguments}\n'
        f'exec {real}/{name} "$@"\n'
        "EOF\n"
        f"chmod 755 {real}/wrapper && ln -sf {real}/wrapper {program}"
    )
    try:
        yield
    finally:
        router.run(
            f"if [ -f {real}/link ]; then ln -sf $(cat {real}/link) {program}"
            f" && rm -f {real}/link; else mv -f {real}/{name} {program}; fi"
        )
