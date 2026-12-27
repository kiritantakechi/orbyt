"""High-level control of the emulated OpenWrt router under test.

``Router`` extends ``Shell`` with OpenWrt system primitives: ``logread``
queries, HTTP and ubus JSON-RPC calls, ``procd`` service inspection,
transactional ``uci`` batches, reboots, upgrades, and VM snapshot
restoration.
"""

import json
import shlex
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from http import HTTPStatus
from typing import TYPE_CHECKING, cast

from orbyt_tests.device.ab import UPGRADE_TIMEOUT
from orbyt_tests.device.clock import set_clock
from orbyt_tests.device.paths import UPGRADE_IMAGE
from orbyt_tests.device.procd import Instance, instance_of
from orbyt_tests.device.shell import BOOT_TIMEOUT, DETACHED_LOG, TERMINAL_CONTROL, Shell
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.net import ip
from orbyt_tests.sandbox.netprobe.terminal import NULL_SESSION

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping
    from pathlib import Path

    from orbyt_tests.model.data import JSONObject

READY_MARK = "- init complete -"
# Final kernel console message emitted immediately before system reset.
RESTART_MARK = "reboot: Restarting system"
# Kernel boot UUID regenerated on every boot.
BOOT_ID = "/proc/sys/kernel/random/boot_id"
# Preinit failsafe console prompt and entry confirmation banner.
FAILSAFE_PROMPT = r"Press the \[f\] key and hit \[enter\] to enter failsafe mode"
FAILSAFE_MARK = r"- failsafe -"
FAILSAFE_TIMEOUT = 120.0
CONSOLE_LINES = 60
# JSON-RPC error code returned by uhttpd-mod-ubus when access is denied.
ACCESS_DENIED = -32002


class Router(Shell):
    """Execute commands and inspect OpenWrt services on the router."""

    def wait_ready(self, timeout: float = BOOT_TIMEOUT) -> None:
        """Wait for SSH and ``procd`` init, then sync the clock."""
        deadline = time.monotonic() + timeout
        self.wait_ssh(timeout)
        self.wait_logged(READY_MARK, timeout=deadline - time.monotonic(), every=2)
        set_clock(self)

    def log(self, by: str, *, lines: int = 20) -> str:
        """Return the last ``lines`` syslog entries matching ``by``."""
        return self.run(f"logread -e {shlex.quote(by)} | tail -n {lines}")

    def has_logged(self, text: str, *, by: str | None = None) -> bool:
        """Return whether syslog holds literal ``text`` since boot."""
        log = "logread" if by is None else f"logread -e {shlex.quote(by)}"
        return self.returncode(f"{log} | grep -qF -- {shlex.quote(text)}") == 0

    def wait_logged(
        self, text: str, *, by: str | None = None, timeout: float, every: float = 1
    ) -> None:
        """Wait until syslog contains literal ``text``."""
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
        headers: Mapping[str, str] | None = None,
        data: bytes | None = None,
        timeout: float = 30,
    ) -> tuple[int, str]:
        """Issue an HTTP GET (or POST ``data``) to ``path``.

        Return the HTTP status code and decoded response body.
        """
        request = urllib.request.Request(
            f"http://{self.address}{path}",
            headers={} if headers is None else dict(headers),
            data=data,
        )
        try:
            # Targets http://<router address> inside the sandbox only.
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
        """Collect diagnostics from the most recent detached command.

        Includes the detached command line, any output captured in
        ``DETACHED_LOG``, and serial console output since launch.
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
        """Reboot into OpenWrt failsafe mode and wait for SSH."""
        console = self.emulator.console
        since = console.mark()
        self.detach("reboot")
        console.wait_for(FAILSAFE_PROMPT, since=since, timeout=BOOT_TIMEOUT)
        self.emulator.send_keys("f\n")
        console.wait_for(FAILSAFE_MARK, since=since, timeout=FAILSAFE_TIMEOUT)
        self.wait_ssh()

    def start_upgrade(self, image: Path, *options: str) -> None:
        """Upload ``image`` and detach ``sysupgrade`` on the router."""
        self.put(image, UPGRADE_IMAGE)
        self.detach(shlex.join(["sysupgrade", *options, UPGRADE_IMAGE]))

    def upgrade(self, image: Path, *options: str) -> None:
        """Upgrade to ``image`` and wait until reboot completes."""
        previous_boot = self.boot_id()
        self.start_upgrade(image, *options)
        self.wait_rebooted(previous_boot, timeout=UPGRADE_TIMEOUT)

    def reboot(
        self, command: str = "reboot", *, while_off: Callable[[], object] | None = None
    ) -> None:
        """Run rebooting ``command`` and wait until ready again.

        If provided, ``while_off`` executes once the kernel logs its
        restart banner after filesystems have unmounted.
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
        """Target the router at LAN ``address`` inside the block."""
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
        """Restore the post-boot snapshot, flush ARP, and set the clock.

        Flushes the runner's neighbor cache entry because failsafe mode
        or network changes during a test may have left a different MAC
        address cached for ``self.address``.
        """
        self.disconnect()
        self.emulator.restore()
        ip("neigh", "flush", "to", self.address)
        set_clock(self)
