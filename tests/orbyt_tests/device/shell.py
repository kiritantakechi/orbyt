"""The router's shell: commands over SSH, and on the serial console.

Commands run over SSH: the runner reaches the router's LAN address from
inside the sandbox. ``Shell`` runs them on labgrid's connection, opens
logins and sessions of their own, copies files, and starts a command
that outlives the connection.
"""

import re
import select
import shlex
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from labgrid.driver import ExecutionError

from orbyt_tests.device.paths import AUTHORIZED_KEYS, scratch
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from labgrid import Target
    from labgrid.driver import SSHDriver

    from orbyt_tests.device.emu import Emulator

SSH_PORT = 22
# ANSI CSI control sequences and carriage returns in interactive output.
TERMINAL_CONTROL = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\r")
BOOT_TIMEOUT = 600.0
# Labgrid diagnostics and ssh exit status for dropped connections.
DEAD_CONNECTION = "Keepalive no longer running"
NO_CONNECTION = "Timeout while waiting for ssh connection"
SSH_FAILED = 255
# Per-command session leader PID file: Dropbear shares one session per
# multiplexed SSH connection, and labgrid abandons timed-out commands
# without killing the remote process group.
COMMAND_PID = scratch("orbyt-tests.pid")
# Short probe timeout used when collecting failure diagnostics.
REACHABLE_TIMEOUT = 5
# Retry window for SSH copies while disk writeback stalls the guest.
RECONNECT_TIMEOUT = 60.0
# Maximum duration of a single file transfer over SSH.
COPY_TIMEOUT = 600
# Interactive login timeout: zsh's initial post-boot start builds its
# completion cache in /tmp under software emulation.
LOGIN_TIMEOUT = 180.0
# Sentinel markers echoed by serial console knock and script completion.
CONSOLE_READY = "console-ready"
CONSOLE_END = "console-end"
CONSOLE_KNOCK = 15.0
# Maximum wait for an open SSH echo session to round-trip a probe line.
ECHO_TIMEOUT = 10.0
# Output capture file for detached reboot/sysupgrade commands.
DETACHED_LOG = scratch("orbyt-detached.log")


def _is_port_open(address: str, port: int) -> bool:
    try:
        with socket.create_connection((address, port), timeout=2):
            return True
    except OSError:
        return False


@dataclass(frozen=True, slots=True)
class Detached:
    """Metadata recorded for a detached command on the router."""

    command: str
    address: str
    console_mark: int


class Session:
    """Dedicated SSH session echoing stdin back over stdout."""

    def __init__(self, process: subprocess.Popen[str]) -> None:
        """Wrap the ``ssh`` client subprocess holding the session."""
        self._process = process

    def answers(self, timeout: float = ECHO_TIMEOUT) -> bool:
        """Return whether a probe echoes back within ``timeout``."""
        stdin, stdout = self._process.stdin, self._process.stdout
        if stdin is None or stdout is None or self._process.poll() is not None:
            return False
        line = "still here\n"
        try:
            stdin.write(line)
            stdin.flush()
        except BrokenPipeError:
            return False
        ready, _, _ = select.select([stdout], [], [], timeout)
        return bool(ready) and stdout.readline() == line


class Shell:
    """Run commands and transfer files over SSH or serial console."""

    def __init__(self, target: Target, emulator: Emulator, key: Path) -> None:
        """Bind to ``target``'s ``SSHDriver`` on ``emulator``."""
        self.target = target
        self.emulator = emulator
        self.key = key
        self.ssh: SSHDriver = target.get_driver("SSHDriver", activate=False)
        self.ssh.keyfile = str(key)
        self.address = str(target.get_resource("NetworkService").address)
        self.detached: Detached | None = None
        # Module name holding module_router across tests, if any.
        self.holder: str | None = None

    def _connected(self) -> SSHDriver:
        self.target.activate(self.ssh)
        return self.ssh

    def disconnect(self) -> None:
        """Deactivate the cached SSH connection before state jumps."""
        self.target.deactivate(self.ssh)

    def _run(self, command: str, timeout: float) -> tuple[list[str], list[str], int]:
        """Run ``command`` over SSH, reconnecting if keepalive died.

        Kills the remote process group via ``COMMAND_PID`` when
        ``command`` exceeds ``timeout``.
        """
        session = f"echo $$ >{COMMAND_PID}; exec setsid sh -c {shlex.quote(command)}"
        try:
            try:
                result = self._connected().run(session, timeout=timeout)
            except ExecutionError as error:
                if DEAD_CONNECTION not in str(error):
                    raise
                self.disconnect()
                result = self._connected().run(session, timeout=timeout)
        except subprocess.TimeoutExpired:
            self.try_run(f'kill -KILL -- -"$(cat {COMMAND_PID})"')
            msg = f"{command!r} did not finish within {timeout:g} s"
            raise TimeoutError(msg) from None
        return cast("tuple[list[str], list[str], int]", result)

    def run(self, command: str, *, timeout: float = 60) -> str:
        """Run ``command`` and return stdout, failing on error."""
        stdout, stderr, code = self._run(command, timeout)
        if code != 0:
            msg = f"{command!r} exited {code}: {'\n'.join(stderr)}"
            raise AssertionError(msg)
        return "\n".join(map(str, stdout))

    def try_run(self, command: str, *, timeout: float = 30) -> str | None:
        """Run ``command`` if reachable, returning None on failure."""
        try:
            stdout, _, code = self._connected().run(command, timeout=timeout)
        except ExecutionError, subprocess.TimeoutExpired:
            self.disconnect()
            return None
        except Exception as error:
            if str(error) != NO_CONNECTION:
                raise
            self.disconnect()
            return None
        if code != 0:
            self.disconnect()
            return None
        return "\n".join(map(str, stdout))

    def returncode(self, command: str, *, timeout: float = 60) -> int:
        """Run ``command`` on the router and return its exit status."""
        _, _, code = self._run(command, timeout)
        return int(code)

    def _ssh(self, *options: str) -> list[str]:
        return [
            "ssh",
            *options,
            "-o",
            "BatchMode=yes",
            "-i",
            str(self.key),
            f"root@{self.address}",
        ]

    def is_reachable(
        self, timeout: int = REACHABLE_TIMEOUT, *, key_exchange: str = ""
    ) -> bool:
        """Return whether a fresh SSH session opens and succeeds."""
        offered = ("-o", f"KexAlgorithms={key_exchange}") if key_exchange else ()
        try:
            subprocess.run(
                [*self._ssh("-o", f"ConnectTimeout={timeout}", *offered), "true"],
                capture_output=True,
                check=True,
                timeout=2 * timeout,
            )
        except subprocess.CalledProcessError, subprocess.TimeoutExpired:
            return False
        return True

    @contextmanager
    def session(self) -> Generator[Session]:
        """Open a standalone echoing SSH session and kill it on exit."""
        with subprocess.Popen(
            [*self._ssh(), "cat"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
        ) as process:
            try:
                yield Session(process)
            finally:
                process.kill()

    def login(self, script: str, *, timeout: float = LOGIN_TIMEOUT) -> str:
        """Run ``script`` in a PTY login shell and return its output.

        Exercises ``/etc/profile`` and ``zsh`` login initialization.
        ``script`` must terminate the shell (e.g., ``exit``); sessions
        exceeding ``timeout`` are killed and raise ``TimeoutError`` with
        partial output attached.
        """
        with subprocess.Popen(
            self._ssh("-tt"),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
        ) as session:
            stdin, stdout = session.stdin, session.stdout
            if stdin is None or stdout is None:
                msg = "ssh has no pipes"
                raise RuntimeError(msg)
            # Drain stdout in parallel so long output never stalls ssh.
            output: list[str] = []
            reader = threading.Thread(
                target=lambda: output.append(stdout.read()), name="login"
            )
            reader.start()
            try:
                stdin.write(script)
                stdin.flush()
                # Keep stdin open until the remote shell exits itself.
                try:
                    session.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    session.kill()
                    session.wait()
                    reader.join()
                    shown = TERMINAL_CONTROL.sub("", "".join(output))
                    msg = (
                        f"the login session did not end within {timeout:g} s;"
                        f" it showed:\n{shown}"
                    )
                    raise TimeoutError(msg) from None
            except BaseException:
                session.kill()
                session.wait()
                raise
            finally:
                reader.join()
        return TERMINAL_CONTROL.sub("", "".join(output))

    def console(self, script: str, *, timeout: float = LOGIN_TIMEOUT) -> str:
        """Run ``script`` on the serial console and return output."""
        console = self.emulator.console
        since = console.mark()
        deadline = time.monotonic() + timeout

        def shows(line: str, mark: int, limit: float) -> bool:
            remaining = min(limit, deadline - time.monotonic())
            try:
                console.wait_for(
                    rf"(?m)^{line}\r?$", since=mark, timeout=max(remaining, 0.0)
                )
            except TimeoutError:
                return False
            return True

        self.emulator.send_keys("\n")
        while True:
            mark = console.mark()
            self.emulator.send_keys(
                f"echo '{CONSOLE_READY[:4]}''{CONSOLE_READY[4:]}'\n"
            )
            if shows(CONSOLE_READY, mark, CONSOLE_KNOCK):
                break
            if time.monotonic() >= deadline:
                return f"{console.text(since)}\n(no shell answered on the console)"
        mark = console.mark()
        self.emulator.send_keys(
            f"{script}; echo '{CONSOLE_END[:4]}''{CONSOLE_END[4:]}'\n"
        )
        if not shows(CONSOLE_END, mark, timeout):
            return f"{console.text(since)}\n(the console did not finish the script)"
        return TERMINAL_CONTROL.sub("", console.text(mark))

    def put(self, local: Path, remote: str) -> None:
        """Copy ``local`` to ``remote`` over SSH, retrying refusals."""
        refused: list[str] = []

        def has_copied() -> bool:
            with local.open("rb") as source:
                copy = subprocess.run(
                    [*self._ssh(), f"cat > {shlex.quote(remote)}"],
                    stdin=source,
                    stderr=subprocess.PIPE,
                    check=False,
                    timeout=COPY_TIMEOUT,
                )
            said = copy.stderr.decode(errors="replace").strip()
            if copy.returncode not in {0, SSH_FAILED}:
                failure = subprocess.CalledProcessError(copy.returncode, copy.args)
                failure.add_note(said)
                raise failure
            refused[:] = [said]
            return copy.returncode == 0

        until(
            has_copied,
            timeout=RECONNECT_TIMEOUT,
            every=2,
            what=f"copy of {local.name} to the router",
            notes=lambda: refused,
        )

    def authorize(self) -> None:
        """Install the harness SSH public key into Dropbear."""
        self.put(self.key.with_suffix(".pub"), AUTHORIZED_KEYS)

    def wait_ssh(self, timeout: float = BOOT_TIMEOUT) -> None:
        """Wait until TCP port 22 accepts connections on the router."""
        self.disconnect()
        until(
            lambda: _is_port_open(self.address, SSH_PORT),
            timeout=timeout,
            every=2,
            what=f"SSH at {self.address}:{SSH_PORT}",
        )

    def detach(self, command: str) -> None:
        """Run ``command`` detached once the parent SSH shell exits.

        Waits for the parent SSH shell PID to exit before running
        ``command`` (e.g., ``reboot`` or ``sysupgrade``) so the SSH RPC
        completes cleanly before the link drops, capturing output in
        ``DETACHED_LOG`` for failure diagnostics if no reboot follows.
        """
        self.detached = Detached(command, self.address, self.emulator.console.mark())
        self.run(
            f"(while kill -0 $$ 2>/dev/null; do sleep 1; done; {command})"
            f" >{DETACHED_LOG} 2>&1 </dev/null &"
        )
