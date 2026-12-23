"""The emulated router under test (r4s-build-foundation D13).

``Router`` is its shell and what OpenWrt runs behind it: the system log,
the web server, procd's services, uci, and the boots. ``reset`` returns
the emulator to its post-boot snapshot.
"""

import json
import shlex
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from http import HTTPStatus
from typing import TYPE_CHECKING, cast

from orbyt_tests.device.clock import set_clock
from orbyt_tests.device.paths import UPGRADE_IMAGE
from orbyt_tests.device.procd import Instance, instance_of
from orbyt_tests.device.shell import BOOT_TIMEOUT, DETACHED_LOG, TERMINAL_CONTROL, Shell
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.net import ip

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping
    from pathlib import Path

    from orbyt_tests.model.data import JSONObject

READY_MARK = "- init complete -"
# The kernel's last words before the machine restarts.
RESTART_MARK = "reboot: Restarting system"
# Where the kernel names the boot, anew at every one.
BOOT_ID = "/proc/sys/kernel/random/boot_id"
# preinit's offer of failsafe mode on the console, and its answer to the
# key.
FAILSAFE_PROMPT = r"Press the \[f\] key and hit \[enter\] to enter failsafe mode"
FAILSAFE_MARK = r"- failsafe -"
FAILSAFE_TIMEOUT = 120.0
CONSOLE_LINES = 60
# The session a call to the web server's ubus endpoint names before it
# has logged in: rpcd's null session, which may only log in.
NULL_SESSION = "0" * 32
# What the endpoint answers a call its session may not make: the
# JSON-RPC error of uhttpd's ubus plugin.
ACCESS_DENIED = -32002


class Router(Shell):
    """Run commands on the router and wait for it."""

    def wait_ready(self, timeout: float = BOOT_TIMEOUT) -> None:
        """Wait until SSH answers and procd has run every init script.

        Then set the clock.
        """
        deadline = time.monotonic() + timeout
        self.wait_ssh(timeout)
        # procd logs through ulog, which writes to logd (not the kernel
        # log) once logd runs, as it does long before init completes.
        self.wait_logged(READY_MARK, timeout=deadline - time.monotonic(), every=2)
        set_clock(self)

    def log(self, by: str, *, lines: int = 20) -> str:
        """Return the system log's last ``lines`` lines of ``by``.

        ``by`` is a pattern of logread's -e that a line matches, such as
        its sender's name: what a failed wait shows of a service.
        """
        return self.run(f"logread -e {shlex.quote(by)} | tail -n {lines}")

    def has_logged(self, text: str, *, by: str | None = None) -> bool:
        """Return whether the system log holds ``text`` since the boot.

        ``by`` is a pattern of logread's -e that the line matches, such
        as its sender's name.
        """
        log = "logread" if by is None else f"logread -e {shlex.quote(by)}"
        return self.returncode(f"{log} | grep -qF -- {shlex.quote(text)}") == 0

    def wait_logged(
        self, text: str, *, by: str | None = None, timeout: float, every: float = 1
    ) -> None:
        """Wait until the system log holds ``text``.

        ``by`` narrows the log as ``has_logged`` does.
        """
        until(
            lambda: self.has_logged(text, by=by),
            timeout=timeout,
            every=every,
            what=f"{text!r} in the log",
        )

    def http(
        self,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        data: bytes | None = None,
        timeout: float = 30,
    ) -> tuple[int, str]:
        """GET ``path`` (POST ``data``) from the router's web server.

        Return the status and the body.
        """
        request = urllib.request.Request(
            f"http://{self.address}{path}", headers=headers or {}, data=data
        )
        try:
            # Always http://<router address>; no other scheme is ever
            # built.
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                return int(response.status), str(
                    response.read().decode(errors="replace")
                )
        except urllib.error.HTTPError as error:
            return int(error.code), str(error.read().decode(errors="replace"))

    def ubus(
        self,
        session: str,
        path: str,
        method: str,
        arguments: Mapping[str, object] | None = None,
        *,
        timeout: float = 30,
    ) -> tuple[int, JSONObject]:
        """Call ``path``'s ``method`` in ``session`` as LuCI's pages do.

        The call goes to the web server's ubus endpoint, which must
        answer within ``timeout``. Return ubus's status and the reply's
        data, empty when it has none; a call the session may not make
        returns ACCESS_DENIED.
        """
        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "call",
            "params": [session, path, method, dict(arguments or {})],
        }
        status, body = self.http(
            "/ubus", data=json.dumps(request).encode(), timeout=timeout
        )
        if status != HTTPStatus.OK:
            msg = f"the ubus endpoint answered {status} to {path} {method}: {body}"
            raise AssertionError(msg)
        reply = cast("JSONObject", json.loads(body))
        if "error" in reply:
            return int(reply["error"]["code"]), {}
        result = reply["result"]
        data = cast("JSONObject", result[1]) if len(result) > 1 else {}
        return int(result[0]), data

    def luci_session(self) -> str:
        """Log in as root, as LuCI's login does; return the session.

        The image has no password set.
        """
        status, reply = self.ubus(
            NULL_SESSION, "session", "login", {"username": "root", "password": ""}
        )
        if status != 0:
            msg = f"LuCI's login was refused: {status} {reply}"
            raise AssertionError(msg)
        return str(reply["ubus_rpc_session"])

    def uci(self, batch: str, *packages: str) -> None:
        """Apply a uci batch and commit ``packages``; reload nothing.

        uci's batch ends well whatever line it refuses, and says why on
        its standard error: a batch it says anything of fails, as the
        push's dry run takes it, and ``packages`` are reverted instead.
        """
        refused = self.run(f"uci batch 2>&1 >/dev/null <<'EOF'\n{batch}\nEOF")
        verb = "revert" if refused else "commit"
        if packages:
            self.run(" && ".join(f"uci {verb} {package}" for package in packages))
        if refused:
            msg = f"uci refused the batch: {refused}\n{batch}"
            raise AssertionError(msg)

    def listed(self, path: str) -> tuple[str, str, str]:
        """Return a file's mode, owner and group, as ``ls -ln`` does."""
        mode, _, owner, group = self.run(f"ls -ln {shlex.quote(path)}").split()[:4]
        return mode, owner, group

    def services(self) -> dict[str, dict[str, Instance]]:
        """Return the instances procd holds, by service and by name."""
        listed = cast(
            "dict[str, JSONObject]", json.loads(self.run("ubus call service list"))
        )
        return {
            service: {
                name: instance_of(state)
                for name, state in held.get("instances", {}).items()
            }
            for service, held in listed.items()
        }

    def instances(self, service: str) -> dict[str, Instance]:
        """Return the instances procd holds of ``service``, by name."""
        request = shlex.quote(json.dumps({"name": service}))
        listed = json.loads(self.run(f"ubus call service list {request}"))
        held = cast(
            "dict[str, JSONObject]", listed.get(service, {}).get("instances", {})
        )
        return {name: instance_of(state) for name, state in held.items()}

    def pids(self, service: str) -> dict[str, int]:
        """Return the process id of each running instance, by name."""
        return {
            name: instance.pid
            for name, instance in self.instances(service).items()
            if instance.pid is not None
        }

    def trigger_commands(self) -> list[dict[str, object]]:
        """Return the commands procd's triggers queued and not ended."""
        report = json.loads(self.run("ubus call service trigger_commands"))
        return cast("list[dict[str, object]]", report["commands"])

    def triggered(self, word: str) -> list[str]:
        """Return the states of the trigger commands holding ``word``.

        Those queued and not ended, with ``word`` one of their command's
        words, such as the init script they run.
        """
        return [
            str(command["state"])
            for command in self.trigger_commands()
            if word in cast("list[str]", command["command"])
        ]

    def boot_id(self) -> str:
        """Return the kernel's boot ID, which changes at every boot."""
        return self.run(f"cat {BOOT_ID}")

    def wait_rebooted(self, previous_boot: str, timeout: float = BOOT_TIMEOUT) -> None:
        """Wait until the router has booted after ``previous_boot``.

        The router must also be ready.

        The old system may still answer while it shuts down, and the
        reboot may cut or hang the connection in the middle of a
        command; each only means waiting on. Only a new boot ID is the
        new system: waiting for it to be ready, which sets its clock,
        starts then, never on the old one.
        """
        deadline = time.monotonic() + timeout
        until(
            lambda: (
                (boot := self.try_run(f"cat {BOOT_ID}")) is not None
                and boot != previous_boot
            ),
            timeout=timeout,
            every=2,
            what="reboot of the router",
            notes=self._detached_notes,
        )
        self.wait_ready(deadline - time.monotonic())

    def _detached_notes(self) -> list[str]:
        """Return what the harness can see of the last detached command.

        (failure-diagnostics D2)

        The command, its output as the system it ran on still holds it,
        and the console since; a part that cannot be had says so.
        """
        detached = self.detached
        if detached is None:
            return ["no command was detached on the router"]
        with self.moved_to(detached.address):
            output = self.try_run(f"cat {DETACHED_LOG}")
        shown = (
            f"its output, at {detached.address}:\n{output}"
            if output is not None
            else f"no system answered at {detached.address}"
        )
        console = self.emulator.console.text(detached.console_mark)
        lines = TERMINAL_CONTROL.sub("", console).splitlines()[-CONSOLE_LINES:]
        return [
            f"the reboot was to follow: {detached.command}",
            shown,
            "the console since:\n" + "\n".join(lines),
        ]

    def reboot_into_failsafe(self) -> None:
        """Reboot into failsafe mode and wait until SSH answers.

        Failsafe mode is taken at the console's offer.
        """
        console = self.emulator.console
        since = console.mark()
        self.detach("reboot")
        console.wait_for(FAILSAFE_PROMPT, since=since, timeout=BOOT_TIMEOUT)
        self.emulator.send_keys("f\n")
        console.wait_for(FAILSAFE_MARK, since=since, timeout=FAILSAFE_TIMEOUT)
        self.wait_ssh()

    def start_upgrade(self, image: Path, *options: str) -> None:
        """Copy ``image`` to the router and have sysupgrade write it.

        sysupgrade runs with ``options``; the caller waits for what
        comes of it.
        """
        self.put(image, UPGRADE_IMAGE)
        self.detach(shlex.join(["sysupgrade", *options, UPGRADE_IMAGE]))

    def upgrade(self, image: Path, *options: str) -> None:
        """Upgrade the router to ``image``; wait until it is back.

        sysupgrade runs with ``options``.
        """
        previous_boot = self.boot_id()
        self.start_upgrade(image, *options)
        self.wait_rebooted(previous_boot)

    def reboot(
        self, command: str = "reboot", *, while_off: Callable[[], object] | None = None
    ) -> None:
        """Run ``command`` and wait until the router is back.

        ``command`` must end in a reboot.

        ``while_off`` runs between the end of the old system and the
        next boot: hardware changed then is changed with the power off,
        after the old system has written out and unmounted everything.
        """
        previous_boot = self.boot_id()
        mark = self.emulator.console.mark()
        self.detach(command)
        if while_off is not None:
            self.emulator.console.wait_for(
                RESTART_MARK, since=mark, timeout=BOOT_TIMEOUT
            )
            while_off()
        self.wait_rebooted(previous_boot)

    @contextmanager
    def moved_to(self, address: str) -> Generator[None]:
        """Reach the router at another LAN address inside the block."""
        service = self.target.get_resource("NetworkService")
        original = self.address
        self.disconnect()
        service.address = self.address = address
        try:
            yield
        finally:
            self.disconnect()
            service.address = self.address = original

    def reset(self) -> None:
        """Return to the state right after boot, at the time of now.

        That state is the emulator's snapshot.

        The runner forgets the router's link-layer address: the router
        at its snapshot may have another one than since (failsafe
        mode's), and nothing on the link says so (snapshot-return D1).
        """
        self.disconnect()
        self.emulator.restore()
        ip("neigh", "flush", "to", self.address)
        set_clock(self)
