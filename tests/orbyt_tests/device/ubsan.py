"""Undefined behavior that traps in a ``ubsan`` build (toolchain-o3 D5).

In the ``ubsan`` profile, every target package is built with UBSan in
trap mode: undefined behavior executes ``brk #0x3e8``, and the kernel
kills the process with SIGTRAP. That image turns on the kernel's report
of unhandled signals (``debug.exception-trace``, which orbyt-ubsan-probe
sets from early boot), so each trap leaves its process, pid and address
in the kernel log, until the router reboots or the emulator returns to
its snapshot, and on the console, whose record the session keeps: the
image prints the kernel's reports there (console level 7, ``pr_info``).
The image keeps its programs' and libraries' symbols, so that the
report names the function too, read from the image's own file
(weekly-ubsan D3).
"""

import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, override

from orbyt_tests.model.elf import function
from orbyt_tests.sandbox.oci import extract_root

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from orbyt_tests.device.router import Router

PROFILE = "ubsan"
PROBE = "orbyt-ubsan-probe"
# arm64_show_signal: "<comm>[<pid>]: unhandled exception: ... User debug
# trap in <file>[<start>+<size>]", then the registers, the user-space pc
# among them.
_UNHANDLED = re.compile(
    r"^(?:\[\s*(?P<time>[0-9.]+)\] )?(?P<process>.+?)\[(?P<pid>[0-9]+)\]: "
    r"unhandled exception: .*User debug trap(?P<where>.*)$"
)
_PC = re.compile(r"^(?:\[\s*[0-9.]+\] )?pc : (?P<pc>[0-9a-f]+)$")
# Where the address is, " in <file>[<offset>,<start>+<size>]": the
# file's name and the address's offset in it.
_WHERE = re.compile(r"^ in (?P<file>[^\[]+)\[(?P<offset>[0-9a-f]+),")
# The registers follow the report within this many lines.
_REGISTERS = 8


@dataclass(frozen=True, slots=True)
class Trap:
    """A process the kernel killed for a trap.

    It records the process's name, pid and address, and when; and the
    function the address is in, once named.
    """

    process: str
    pid: int
    pc: str
    where: str
    time: str
    function: str = ""

    @property
    def place(self) -> tuple[str, int] | None:
        """Return the file the address is in, and its offset there.

        None if the kernel's report does not say.
        """
        found = _WHERE.match(self.where)
        return (str(found["file"]), int(found["offset"], 16)) if found else None

    @override
    def __str__(self) -> str:
        """Render the trap.

        The form is ``process[pid] at pc <pc> in <file>[<mapping>]``,
        then the function in parentheses once named.
        """
        named = f" ({self.function})" if self.function else ""
        return f"{self.process}[{self.pid}] at pc {self.pc}{self.where}{named}"


def parse(log: str) -> list[Trap]:
    """Return the user-space traps the kernel log ``log`` reports."""
    lines = log.splitlines()
    traps = []
    for index, line in enumerate(lines):
        if not (report := _UNHANDLED.match(line)):
            continue
        following = lines[index + 1 : index + 1 + _REGISTERS]
        pcs = [found["pc"] for found in map(_PC.match, following) if found]
        traps.append(
            Trap(
                process=report["process"],
                pid=int(report["pid"]),
                pc=pcs[0] if pcs else "unknown",
                where=report["where"],
                time=report["time"] or "",
            )
        )
    return traps


class Traps:
    """The traps of a ``ubsan`` build's router (test-controls D7).

    Each trap is reported once.

    Read from two records of the kernel's reports: the kernel log, whole
    for the router's current boot whenever the router answers, and the
    serial console's, which keeps the reports of every boot of the
    session, so that a reboot, a power cut, a return to the snapshot or
    an SSH session that failed takes none of them away. A report is one
    trap by its process, pid and kernel time, taken from the kernel log
    first, where it never arrives in part. ``functions``, given a file's
    name and an offset in it, names the function there (Functions).
    """

    def __init__(
        self,
        router: Router,
        functions: Callable[[str, int], str | None] | None = None,
    ) -> None:
        """Watch the kernel log and the console of ``router``."""
        self._router = router
        self._functions = functions
        self._seen: set[tuple[str, int, str]] = set()

    def _named(self, trap: Trap) -> Trap:
        """Return ``trap`` with its address's function, if known."""
        if self._functions is None or (place := trap.place) is None:
            return trap
        return replace(trap, function=self._functions(*place) or "")

    def new(self) -> list[Trap]:
        """Return traps in the records that no earlier call returned."""
        logs = (
            self._router.try_run("dmesg") or "",
            self._router.emulator.console.text(),
        )
        found = []
        for trap in (trap for log in logs for trap in parse(log)):
            report = (trap.process, trap.pid, trap.time)
            if report not in self._seen:
                self._seen.add(report)
                found.append(self._named(trap))
        return found


class Functions:
    """Names the function at an offset of a file of the image.

    The image is the router's disk; its root filesystem is extracted at
    the first trap, and a file is found by its name, which is all the
    kernel's report gives: a name that two files have names none.
    """

    def __init__(self, disk: Path, root: Path) -> None:
        """Read the image's files from ``disk``, extracted to ``root``.

        Nothing is extracted until a trap asks.
        """
        self._disk = disk
        self._root = root
        self._files: dict[str, list[Path]] | None = None

    def _extracted(self) -> dict[str, list[Path]]:
        """Return the image's files by name; extract them at first."""
        if self._files is None:
            extract_root(self._disk, self._root)
            files: defaultdict[str, list[Path]] = defaultdict(list)
            for path in self._root.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    files[path.name].append(path)
            self._files = dict(files)
        return self._files

    def __call__(self, name: str, offset: int) -> str | None:
        """Return the function at ``offset`` of the image's ``name``.

        Say why there is none when the image could not be read.
        """
        try:
            files = self._extracted()
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            return f"no function named: the image was not read: {error}"
        match files.get(name, []):
            case [path]:
                return function(path.read_bytes(), offset)
            case _:
                return None


def report(traps: list[Trap], when: str) -> str | None:
    """Return the failure ``traps`` make, naming each; None for none."""
    if not traps:
        return None
    lines = "\n".join(f"  {trap}" for trap in traps)
    return f"undefined behavior trapped {when}:\n{lines}"
