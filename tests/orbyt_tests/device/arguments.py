"""Recording the arguments a program of the router is run with.

A secret a program takes must not be among its arguments, which every
local process can read: a test has the program record its arguments
while the router does what the test asks, and reads them after.
"""

from contextlib import contextmanager
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from orbyt_tests.device.paths import scratch

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.device.router import Router


@contextmanager
def recorded(router: Router, program: str, arguments: str) -> Generator[None]:
    """Have every run of ``program`` record its arguments meanwhile.

    The arguments go to ``arguments``, a line for each run.

    ``program`` is a link to a binary that acts by the name it runs
    under, as BusyBox's applets are: a wrapper in its place records the
    arguments, then runs the binary under that name with the same
    standard input.
    """
    name = PurePosixPath(program).name
    real = scratch(f"orbyt-test-{name}")
    target = router.run(f"readlink {program}")
    router.run(
        f"mkdir -p {real} && ln -sf $(readlink -f {program}) {real}/{name}"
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
        router.run(f"ln -sf {target} {program}")
