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
# Terminal control in a login session's output: CSI sequences and
# carriage returns.
TERMINAL_CONTROL = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\r")
BOOT_TIMEOUT = 600.0
# A connection the router stopped answering: labgrid says so before it
# runs a command, and ssh exits with this status.
DEAD_CONNECTION = "Keepalive no longer running"
NO_CONNECTION = "Timeout while waiting for ssh connection"
SSH_FAILED = 255
# Each command runs in a session of its own, whose shell records its PID
# here: dropbear runs every command of a connection in the connection's
# one session, and labgrid gives up on a command past its time limit
# without ending it, which would go on holding what it holds, such as
# orbyt-sync's lock (test-fidelity D9).
COMMAND_PID = scratch("orbyt-tests.pid")
# How long a failure's report waits for a new connection to the router
# before it says that the router does not answer (test-fidelity D10).
REACHABLE_TIMEOUT = 5
# How long a new connection is tried: the emulator stops answering while
# the disk it runs from catches up with a burst of writes.
RECONNECT_TIMEOUT = 60.0
# How long a file's copy to the router may take.
COPY_TIMEOUT = 600
# How long an interactive login may take: zsh's first start after a boot
# builds its completion dump in /tmp, 21 to 26 s under TCG on an idle
# host and several times that on a busy one (2026-10-03); later logins
# take 7 to 9 s.
LOGIN_TIMEOUT = 180.0
# The serial console's shell answers a knock with this line, and a
# script's end with that one; the typed commands, which the console
# echoes, hold neither.
CONSOLE_READY = "console-ready"
CONSOLE_END = "console-end"
CONSOLE_KNOCK = 15.0
# How long an open session has to echo a line back.
ECHO_TIMEOUT = 10.0
# Where a detached command's output goes on the router, which the reboot
# it leads to clears; and how much of the console a reboot that does not
# come shows (failure-diagnostics D1, D2).
DETACHED_LOG = scratch("orbyt-detached.log")


def _is_port_open(address: str, port: int) -> bool:
    try:
        with socket.create_connection((address, port), timeout=2):
            return True
    except OSError:
        return False


@dataclass(frozen=True, slots=True)
class Detached:
    """A command detached on the router.

    It records what the command was, where it ran, and the console's
    mark then.
    """

    command: str
    address: str
    console_mark: int


class Session:
    """A session of its own on the router, which echoes its input."""

    def __init__(self, process: subprocess.Popen[str]) -> None:
        """Wrap the ssh client that runs the session."""
        self._process = process

    def answers(self, timeout: float = ECHO_TIMEOUT) -> bool:
        """Return whether the session echoes a line back in time."""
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
    """Run commands on the router."""

    def __init__(self, target: Target, emulator: Emulator, key: Path) -> None:
        """Bind to the SSHDriver of ``target`` on ``emulator``.

        Log in with ``key``.

        root has no password on a fresh router, and dropbear lets it in
        without one; the key logs in once it has one.
        """
        self.target = target
        self.emulator = emulator
        self.key = key
        self.ssh: SSHDriver = target.get_driver("SSHDriver", activate=False)
        self.ssh.keyfile = str(key)
        self.address = str(target.get_resource("NetworkService").address)
        self.detached: Detached | None = None
        # The module whose fixtures keep the router from test to test,
        # if one does.
        self.holder: str | None = None

    def _connected(self) -> SSHDriver:
        self.target.activate(self.ssh)
        return self.ssh

    def disconnect(self) -> None:
        """Close the SSH connection, e.g. before the state jumps."""
        self.target.deactivate(self.ssh)

    def _run(self, command: str, timeout: float) -> tuple[list[str], list[str], int]:
        """Run ``command`` over SSH, on a new connection if one died.

        labgrid refuses a command on a dead connection before running
        it, so running it on a new one runs it once. Past ``timeout``
        the command's session goes, with every process in it, and the
        command fails as a timeout.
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
            # A router that does not take the kill has nothing running
            # for us either.
            self.try_run(f'kill -KILL -- -"$(cat {COMMAND_PID})"')
            msg = f"{command!r} did not finish within {timeout:g} s"
            raise TimeoutError(msg) from None
        return cast("tuple[list[str], list[str], int]", result)

    def run(self, command: str, *, timeout: float = 60) -> str:
        """Run a shell command on the router and return its stdout.

        Fail on a non-zero exit.
        """
        stdout, stderr, code = self._run(command, timeout)
        if code != 0:
            msg = f"{command!r} exited {code}: {'\n'.join(stderr)}"
            raise AssertionError(msg)
        return "\n".join(map(str, stdout))

    def try_run(self, command: str, *, timeout: float = 30) -> str | None:
        """Run a shell command if the router answers; return its stdout.

        Return None if the router does not answer or the command fails.

        For states the router passes through while it reboots, when SSH
        comes and goes, or hangs while the old system goes down.
        """
        try:
            stdout, _, code = self._connected().run(command, timeout=timeout)
        except ExecutionError, subprocess.TimeoutExpired:
            # A command cut short: its connection's end, or its time
            # limit, past which labgrid leaves its ssh client running
            # (the disconnect ends it).
            self.disconnect()
            return None
        except Exception as error:
            # A connection that never came up: labgrid raises it bare.
            if str(error) != NO_CONNECTION:
                raise
            self.disconnect()
            return None
        if code != 0:
            self.disconnect()
            return None
        return "\n".join(map(str, stdout))

    def returncode(self, command: str, *, timeout: float = 60) -> int:
        """Run a shell command on the router; return its exit status."""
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
        """Return whether the router takes a new SSH connection in time.

        The connection must open within ``timeout`` and run a command,
        its client offering ``key_exchange`` alone when one is named.

        A fresh connection, apart from labgrid's, which waits two
        minutes for one.
        """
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
        """Open an SSH session apart from labgrid's; end it on leaving.

        The session runs cat, which echoes what it is sent.
        """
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
        """Log in interactively, type ``script``; return the output.

        The login has a terminal.

        This is a real login shell, unlike run(), so /etc/profile and
        the zsh hand-over apply. The script should end with ``exit``. A
        session still running at ``timeout`` is ended, and fails as a
        timeout with what it showed (test-fidelity D9).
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
            # Read while the session runs: a long output would fill the
            # pipe and stall ssh. The thread alone appends; the list is
            # read after it ended.
            output: list[str] = []
            reader = threading.Thread(
                target=lambda: output.append(stdout.read()), name="login"
            )
            reader.start()
            stdin.write(script)
            stdin.flush()
            # Keep stdin open: at end of input ssh would end the session
            # before the shell has read the script. The script's own
            # exit ends it.
            try:
                session.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                # The router's shell goes with ssh: its pseudo-terminal
                # hangs up.
                session.kill()
                session.wait()
                reader.join()
                shown = TERMINAL_CONTROL.sub("", "".join(output))
                msg = (
                    f"the login session did not end within {timeout:g} s;"
                    f" it showed:\n{shown}"
                )
                raise TimeoutError(msg) from None
            reader.join()
        return TERMINAL_CONTROL.sub("", "".join(output))

    def console(self, script: str, *, timeout: float = LOGIN_TIMEOUT) -> str:
        """Run ``script`` in the serial console's shell; return output.

        For a router that ssh cannot reach. Enter activates the
        console's shell, whose login takes a while, so a knock repeats
        until the shell answers. A console that never answers, or never
        finishes, is said so after what it showed meanwhile.
        """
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
        """Copy a local file to the router over ssh.

        dropbear has no sftp server.

        A connection the router does not take is tried again for a
        while; any other failure fails at once.
        """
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
        """Let the harness's key in as root, for a root with a password.

        A fresh install lets root in without one.
        """
        self.put(self.key.with_suffix(".pub"), AUTHORIZED_KEYS)

    def wait_ssh(self, timeout: float = BOOT_TIMEOUT) -> None:
        """Wait until the router answers on SSH in any mode."""
        self.disconnect()
        until(
            lambda: _is_port_open(self.address, SSH_PORT),
            timeout=timeout,
            every=2,
            what=f"SSH at {self.address}:{SSH_PORT}",
        )

    def detach(self, command: str) -> None:
        """Start a command that outlives the connection.

        Such commands are reboot, sysupgrade and the like.

        It starts once the shell that started it has exited, so that
        the command's answer is back over SSH before what it does to the
        router cuts the connection (test-hygiene D2). Its output goes to
        a file on the router, which the reboot it leads to clears; a
        command that does not reboot the router leaves it for the wait
        to show (failure-diagnostics D1).
        """
        self.detached = Detached(command, self.address, self.emulator.console.mark())
        self.run(
            f"(while kill -0 $$ 2>/dev/null; do sleep 1; done; {command})"
            f" >{DETACHED_LOG} 2>&1 </dev/null &"
        )
