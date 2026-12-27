"""UndefinedBehaviorSanitizer kernel trap detection in ``ubsan`` builds.

In the ``ubsan`` build profile, target packages compile with UBSan in
trap mode (``brk #0x3e8`` on arm64, delivering ``SIGTRAP``). Early boot
enables ``debug.exception-trace`` via ``orbyt-ubsan-probe`` and prints
``pr_info`` kernel messages to the serial console, recording process
name, PID, and faulting instruction offset across both ``dmesg`` and the
persistent console log. Unstripped ELF symbol tables in the factory
rootfs resolve faulting offsets back to function names.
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
# arm64_show_signal format: "<comm>[<pid>]: unhandled exception: ...
# User debug trap in <file>[<start>+<size>]" followed by register dump.
_UNHANDLED = re.compile(
    r"^(?:\[\s*(?P<time>[0-9.]+)\] )?(?P<process>.+?)\[(?P<pid>[0-9]+)\]: "
    r"unhandled exception: .*User debug trap(?P<where>.*)$"
)
_PC = re.compile(r"^(?:\[\s*[0-9.]+\] )?pc : (?P<pc>[0-9a-f]+)$")
# Faulting binary mapping " in <file>[<offset>,<start>+<size>]".
_WHERE = re.compile(r"^ in (?P<file>[^\[]+)\[(?P<offset>[0-9a-f]+),")
# Maximum lines scanned after the exception banner to locate `pc :`.
_REGISTERS = 8


@dataclass(frozen=True, slots=True)
class Trap:
    """User-space ``SIGTRAP`` exception logged by the kernel."""

    process: str
    pid: int
    pc: str
    where: str
    time: str
    function: str = ""

    @property
    def place(self) -> tuple[str, int] | None:
        """Return ``(file, offset)`` parsed from ``where``, or None."""
        found = _WHERE.match(self.where)
        return (str(found["file"]), int(found["offset"], 16)) if found else None

    @override
    def __str__(self) -> str:
        """Format process, PID, PC, mapping, and function name."""
        named = f" ({self.function})" if self.function else ""
        return f"{self.process}[{self.pid}] at pc {self.pc}{self.where}{named}"


def parse(log: str) -> list[Trap]:
    """Extract user-space debug traps from kernel log ``log``."""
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
    """Deduplicating UBSan trap collector across ``dmesg`` and serial.

    Reads ``dmesg`` first (guaranteed line-intact for the current boot)
    and then the cumulative session serial console buffer (preserving
    traps across reboots, power cuts, and VM snapshot restores), keying
    each unique trap by ``(process, pid, kernel_timestamp)``.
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
