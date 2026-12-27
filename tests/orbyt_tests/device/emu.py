"""QEMU board emulator control: power, VM snapshots, and serial console.

``Emulator`` drives the QEMU target prepared by ``emu-prepare``
(``orbyt_tests.device.prepare``); ``Console`` continuously drains its
serial console into memory and a persistent log file.
"""

import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from pexpect import TIMEOUT

from orbyt_tests.device.prepare import BOOT_DISK_ID, DISK_FILE, OVERLAY_FILE
from orbyt_tests.model import process
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path

    from labgrid import Target
    from labgrid.driver import QEMUDriver

    from orbyt_tests.model.data import JSONObject

# Per-run and cumulative QEMU trace logs recording watchdog resets and
# shutdown requests alongside timestamps.
QEMU_LOG = "qemu.log"
QEMU_RUN_LOG = "qemu-run.log"
QEMU_TRACES = ("watchdog_perform_action", "qemu_system_shutdown_request")
UNPLUG_TIMEOUT = 30


class ConsoleEndedError(Exception):
    """Raised when the serial console closes or fails during a wait."""


class Console:
    """Background reader that drains the guest serial console.

    QEMU's PL011 UART emits one byte per write, each consuming a socket
    buffer slot on labgrid's UNIX socket; leaving it unread stalls the
    guest within a few hundred bytes. A daemon thread drains output into
    an in-memory buffer and appends to ``log``. If QEMU exits or reading
    errors out, active ``wait_for`` calls abort immediately.
    """

    def __init__(self, read: Callable[[int, float], bytes], log: Path) -> None:
        """Drain ``read(size, timeout)`` into memory and ``log``.

        ``read`` raises ``pexpect.TIMEOUT`` when idle and returns
        ``b""`` on EOF.
        """
        self._read = read
        self._log = log
        self._data = bytearray()
        self._changed = threading.Condition()  # guards: self._data and self._ended
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._ended: tuple[str, BaseException | None] | None = None

    def start(self) -> None:
        """Start the console reader thread after powering on the VM."""
        self._stop.clear()
        with self._changed:
            self._ended = None
        self._thread = threading.Thread(target=self._drain, name="console", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop and join the console reader thread before power-off."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def _drain(self) -> None:
        with self._log.open("ab") as log:
            while not self._stop.is_set():
                try:
                    chunk = self._read(4096, 0.2)
                except TIMEOUT:
                    continue
                # Propagate unexpected read failures to waiting callers
                # rather than letting them hang until timeout.
                except Exception as error:  # noqa: BLE001
                    self._end("the console cannot be read", error)
                    return
                if not chunk:
                    self._end("the console ended: QEMU closed it", None)
                    return
                log.write(chunk)
                log.flush()
                with self._changed:
                    self._data += chunk
                    self._changed.notify_all()

    def mark(self) -> int:
        """Return the current byte offset in the console buffer."""
        with self._changed:
            return len(self._data)

    def text(self, since: int = 0) -> str:
        """Return decoded console output from byte offset ``since``."""
        with self._changed:
            return self._data[since:].decode(errors="replace")

    def _end(self, reason: str, error: BaseException | None) -> None:
        with self._changed:
            self._ended = (reason, error)
            self._changed.notify_all()

    def wait_for(self, pattern: str, *, since: int, timeout: float) -> str:
        """Wait until regex ``pattern`` appears after ``since``.

        Raise ``ConsoleEndedError`` immediately if the console closes
        before matching.
        """
        regex = re.compile(pattern.encode())
        deadline = time.monotonic() + timeout
        with self._changed:
            while (match := regex.search(self._data, since)) is None:
                if self._ended is not None:
                    reason, error = self._ended
                    msg = f"{reason}, without {pattern!r}"
                    raise ConsoleEndedError(msg) from error
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    msg = f"the console never showed {pattern!r}"
                    raise TimeoutError(msg)
                self._changed.wait(remaining)
            return match.group().decode(errors="replace")


@dataclass(frozen=True, slots=True)
class PluggedDisk:
    """USB disk image attached to an emulated xHCI port."""

    image: Path
    port: int


class Emulator:
    """Power, VM snapshots, USB hotplug, and serial console of QEMU."""

    SNAPSHOT = "booted"

    def __init__(self, target: Target, directory: Path, console_log: Path) -> None:
        """Bind to ``target``'s ``QEMUDriver`` in ``directory``."""
        self.target = target
        self.qemu: QEMUDriver = target.get_driver("QEMUDriver", activate=False)
        self.console = Console(self._read_console, console_log)
        # Monotonic power-on count used to scope per-VM I/O throttles.
        self.runs = 0
        self.log = console_log.with_name(QEMU_LOG)
        self.run_log = console_log.with_name(QEMU_RUN_LOG)
        traces = (f"-trace {event}" for event in QEMU_TRACES)
        self.qemu.extra_args = " ".join(
            (str(self.qemu.extra_args), *traces, f"-msg timestamp=on -D {self.run_log}")
        )
        self.disk = directory / DISK_FILE
        self.overlay = directory / OVERLAY_FILE
        # Hot-plugged USB disks re-attached across power cycles.
        self.plugged: dict[str, PluggedDisk] = {}

    def reset_disk(self) -> None:
        """Create a fresh copy-on-write qcow2 overlay over the disk."""
        process.run(
            "qemu-img",
            *("create", "-q", "-f", "qcow2"),
            *("-b", str(self.disk), "-F", "raw", str(self.overlay)),
        )

    def _read_console(self, size: int, timeout: float) -> bytes:
        # Call _read directly so continuous background polling does not
        # emit labgrid step events on every 200 ms poll.
        return cast("bytes", self.qemu._read(size=size, timeout=timeout))  # noqa: SLF001

    def power_on(self) -> None:
        """Start QEMU, re-attach USB disks, and drain the console.

        A fresh QEMU process starts without QMP-attached USB devices,
        whereas physical USB disks remain plugged across a power cut.
        """
        self.target.activate(self.qemu)
        self.qemu.on()
        self.runs += 1
        try:
            for name, disk in self.plugged.items():
                self._attach(name, disk)
            self.console.start()
        except BaseException:
            self.console.stop()
            self.qemu.off()
            raise

    def power_cut(self) -> None:
        """Terminate QEMU immediately while preserving disk state."""
        self.console.stop()
        self.qemu.off()
        if self.run_log.exists():
            with self.log.open("a", encoding="utf-8") as log:
                log.write(self.run_log.read_text(encoding="utf-8"))
            self.run_log.unlink()

    def logged(self) -> str:
        """Return cumulative QEMU trace output across all runs."""
        return "".join(
            path.read_text(encoding="utf-8")
            for path in (self.log, self.run_log)
            if path.exists()
        )

    def _monitor(self, command_line: str) -> None:
        # HMP reports errors as non-empty output text, not QMP errors.
        output = str(
            self.qemu.monitor_command(
                "human-monitor-command", {"command-line": command_line}
            )
        )
        if output.strip():
            msg = f"{command_line}: {output.strip()}"
            raise RuntimeError(msg)

    def save(self) -> None:
        """Save VM memory and disk state to the post-boot snapshot."""
        self._monitor(f"savevm {self.SNAPSHOT}")

    def restore(self) -> None:
        """Restore VM memory and disk from the post-boot snapshot."""
        self._monitor(f"loadvm {self.SNAPSHOT}")

    def _limit_writes(self, bps: int) -> None:
        limits = dict.fromkeys(("bps", "bps_rd", "iops", "iops_rd", "iops_wr"), 0)
        self.qemu.monitor_command(
            "block_set_io_throttle", {"id": BOOT_DISK_ID, "bps_wr": bps, **limits}
        )

    @contextmanager
    def throttled_writes(self, bps: int) -> Generator[None]:
        """Limit boot-disk writes to ``bps`` bytes/s within the block.

        Clears the limit on context exit if the same QEMU instance is
        still running.
        """
        run = self.runs
        self._limit_writes(bps)
        try:
            yield
        finally:
            if self.runs == run and self.qemu.status:
                self._limit_writes(0)

    def write_limit(self) -> int:
        """Return the boot disk's write limit in bytes per second.

        Return 0 for none.
        """
        blocks = cast("list[JSONObject]", self.qemu.monitor_command("query-block"))
        # A device's qdev is its id, or its QOM path, which holds the
        # id.
        (disk,) = (
            block
            for block in blocks
            if BOOT_DISK_ID in block.get("qdev", "").split("/")
        )
        return int(disk["inserted"]["bps_wr"])

    def send_keys(self, text: str) -> None:
        """Type on the serial console."""
        self.qemu.write(text.encode())

    def plug_disk(self, name: str, image: Path, port: int) -> None:
        """Plug ``image`` in as a USB SSD on xHCI port ``port``.

        The disk is UAS, as the boards' data disks are.

        The disk's SCSI product name is ``name``, which the guest shows
        as its model. The machine's snapshot holds no such disk (a raw
        image takes no internal snapshot), so a disk must be unplugged
        before the machine is restored.
        """
        disk = PluggedDisk(image, port)
        self._attach(name, disk)
        self.plugged[name] = disk

    def _attach(self, name: str, disk: PluggedDisk) -> None:
        file = {"driver": "file", "filename": str(disk.image)}
        self.qemu.monitor_command(
            "blockdev-add", {"driver": "raw", "node-name": name, "file": file}
        )
        uas = {
            "driver": "usb-uas",
            "id": f"{name}-uas",
            "bus": "xhci.0",
            "port": str(disk.port),
        }
        self.qemu.monitor_command("device_add", uas)
        scsi = {
            "driver": "scsi-hd",
            "id": f"{name}-hd",
            "bus": f"{name}-uas.0",
            "drive": name,
            "product": name,
        }
        self.qemu.monitor_command("device_add", scsi)
        # A hot-plugged usb-uas waits for its disk: only now it appears
        # on the port.
        self.qemu.monitor_command(
            "qom-set",
            {
                "path": f"/machine/peripheral/{name}-uas",
                "property": "attached",
                "value": True,
            },
        )

    def unplug_disk(self, name: str) -> None:
        """Pull a disk plug_disk() plugged in."""
        del self.plugged[name]
        self.qemu.monitor_command("device_del", {"id": f"{name}-uas"})
        # The drive is free once the disk device has let it go, which
        # QEMU finishes a little after the device is gone.
        until(
            lambda: not self._is_drive_in_use(name),
            timeout=UNPLUG_TIMEOUT,
            every=0.2,
            what=f"unplug of {name}",
        )
        self.qemu.monitor_command("blockdev-del", {"node-name": name})

    def _is_drive_in_use(self, name: str) -> bool:
        """Return whether a block backend still holds drive ``name``."""
        blocks = self.qemu.monitor_command("query-block")
        return any(
            block.get("inserted", {}).get("node-name") == name for block in blocks
        )
