"""Kernel module-request interception via ``/proc/sys/kernel/modprobe``.

``module_requests`` records requested module aliases together with the
waiting processes that triggered them.
"""

import shlex
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.device.paths import scratch

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from orbyt_tests.device.router import Router

# The kernel's module loader, which it runs to load a module a request
# names, as a device asked for by a name no device has makes it, and a
# stand-in that records each request in a file instead. A process that
# asks waits in MODULE_WAIT until the loader ends: the stand-in records
# each waiting process too, by its mark, the value of ASKER in its
# environment, and by its name.
MODULE_LOADER = "/proc/sys/kernel/modprobe"
MODULE_REQUESTS = scratch("module-requests")
REQUEST_RECORDER = scratch("record-module-request")
MODULE_WAIT = "call_usermodehelper_exec"
ASKER = "ORBYT_TESTS_ASKER"
# One record a request, written at once: two requests can be recorded
# at the same time.
RECORDER = rf"""#!/bin/sh
record="request $*"
for process in /proc/[0-9]*; do
    waits=
    read -r waits 2>/dev/null <"$process/wchan"
    [ "$waits" = {MODULE_WAIT} ] || continue
    name=
    read -r name 2>/dev/null <"$process/comm"
    mark=$(tr '\0' '\n' 2>/dev/null <"$process/environ" | sed -n 's/^{ASKER}=//p')
    record="$record
asker $mark $name"
done
printf '%s\n' "$record" >>{MODULE_REQUESTS}
"""


@dataclass(frozen=True, slots=True)
class ModuleRequest:
    """A module the kernel was asked for, as the stand-in records it."""

    # The loader's arguments, such as ``-q -- netdev-pppoe-wan``.
    arguments: str
    # The processes that waited on it, each by its mark ("" without one)
    # and its name.
    askers: tuple[tuple[str, str], ...]

    def was_asked_by(self, mark: str) -> bool:
        """Return whether a process with ``mark`` waited on it."""
        return any(asker == mark for asker, _ in self.askers)


def _recorded(records: str) -> list[ModuleRequest]:
    """Return the requests the loader's stand-in recorded, in order."""
    requests: list[ModuleRequest] = []
    for line in records.splitlines():
        kind, _, rest = line.partition(" ")
        if kind == "request":
            requests.append(ModuleRequest(rest, ()))
        elif kind == "asker" and requests:
            mark, _, name = rest.partition(" ")
            last = requests.pop()
            requests.append(ModuleRequest(last.arguments, (*last.askers, (mark, name))))
    return requests


def marked(mark: str, command: str) -> str:
    """Return ``command`` with ``mark`` in its processes' environment.

    ``module_requests`` records a module request one of them
    makes as asked by ``mark``.
    """
    return f"export {ASKER}={shlex.quote(mark)}; {command}"


@contextmanager
def module_requests(router: Router) -> Generator[Callable[[], list[ModuleRequest]]]:
    """Record the modules the kernel is asked for inside the block.

    Yield a function that returns the requests so far, each with
    the processes that asked (``marked`` tells a command's apart).
    The kernel runs a stand-in that records them in place of its
    loader, which loads nothing meanwhile and is put back on
    leaving.
    """
    loader = router.run(f"cat {MODULE_LOADER}")
    router.run(
        f"printf %s {shlex.quote(RECORDER)}"
        f" >{REQUEST_RECORDER} && chmod +x {REQUEST_RECORDER}"
        f" && : >{MODULE_REQUESTS} && echo {REQUEST_RECORDER} >{MODULE_LOADER}"
    )
    try:
        yield lambda: _recorded(router.run(f"cat {MODULE_REQUESTS}"))
    finally:
        router.run(
            f"echo {shlex.quote(loader)} >{MODULE_LOADER}"
            f" && rm -f {REQUEST_RECORDER} {MODULE_REQUESTS}"
        )
