"""Rootless network sandbox around the board emulator.

``scripts/test.sh`` launches pytest inside ``unshare --user
--map-root-user --net --mount``, so every operation here runs as root in
a private user, network, and mount namespace without touching the host.
``Network`` constructs and tears down a ``Topology``.

Each child network namespace is held open by a ``sleep`` process started
under ``unshare --net``. Commands enter via ``nsenter`` in a fresh mount
namespace with a private ``/sys`` sysfs mount, matching ``ip netns
exec`` without requiring ``/run/netns`` or host root privileges.
"""

import json
import signal
import subprocess
import sys
from contextlib import AbstractContextManager, ExitStack, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast, override

from orbyt_tests.model import process
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import internet, isp, netprobe
from orbyt_tests.sandbox.layout import Layout
from orbyt_tests.sandbox.topology import Daemon, Namespace, Port, Topology

if TYPE_CHECKING:
    from collections.abc import Generator
    from types import TracebackType

UDHCPC_SCRIPT = Path(__file__).with_name("udhcpc.sh")
# Maximum wait for daemon readiness, and settle window for daemons that
# expose no listening socket or marker file.
DAEMON_READY_TIMEOUT = 30
DAEMON_SETTLE = 0.5
# Maximum wait for a newly spawned namespace holder to complete unshare.
NAMESPACE_TIMEOUT = 5
# Run each namespace command in a private mount namespace with its own
# sysfs mounted on /sys so /sys/class/net reflects the namespace's links
# (required by multiqueue TUN users such as wireguard-go/tailscaled).
# exec preserves the PID so signals reach the target process directly.
OWN_SYSFS = (
    "unshare",
    "--mount",
    "--",
    "sh",
    "-c",
    'mount -t sysfs sysfs /sys && exec "$@"',
    "sh",
)


def ip(*args: str) -> str:
    """Run ``ip`` in the root sandbox namespace and return stdout."""
    return process.run("ip", *args)


class Netns(AbstractContextManager["Netns"]):
    """Network namespace held open by a background process."""

    def __init__(self, name: str) -> None:
        """Create namespace ``name``, kept alive until context exit."""
        self.name = name
        self._daemons = ExitStack()
        own = Path("/proc/self/ns/net").stat().st_ino
        self._holder = subprocess.Popen(["unshare", "--net", "--", "sleep", "infinity"])
        try:
            until(
                lambda: Path(self.path).stat().st_ino != own,
                timeout=NAMESPACE_TIMEOUT,
                every=0.01,
                what=f"namespace {name}",
            )
        except BaseException:
            # Clean up the holder process on setup failure.
            self._holder.kill()
            self._holder.wait()
            raise

    @property
    def path(self) -> str:
        """Return the ``/proc`` network namespace path of the holder."""
        return f"/proc/{self._holder.pid}/ns/net"

    @property
    def pid(self) -> int:
        """Return the holder PID for ``ip link set ... netns <pid>``."""
        return self._holder.pid

    def argv(self, *command: str) -> list[str]:
        """Return ``command`` prefixed to run inside this namespace."""
        return ["nsenter", f"--net={self.path}", "--", *OWN_SYSFS, *command]

    def run(self, *command: str, timeout: float = 30) -> str:
        """Run ``command`` inside the namespace and return stdout.

        Annotate failures with the namespace name.
        """
        try:
            return process.run(*self.argv(*command), timeout=timeout)
        except subprocess.CalledProcessError as error:
            error.add_note(f"in {self.name}")
            raise

    def spawn(
        self,
        *command: str,
        stdin: int = subprocess.DEVNULL,
        stdout: int | None = None,
    ) -> subprocess.Popen[bytes]:
        """Spawn a background command inside the namespace."""
        return subprocess.Popen(self.argv(*command), stdin=stdin, stdout=stdout)

    def probe(self, *args: str, timeout: float = 30) -> netprobe.Seen:
        """Run a ``netprobe`` subcommand here and return parsed JSON."""
        output = self.run(
            sys.executable, "-m", "orbyt_tests.sandbox.netprobe", *args, timeout=timeout
        )
        return cast("netprobe.Seen", json.loads(output))

    def try_probe(self, *args: str) -> netprobe.Seen | None:
        """Run ``probe``, returning None on non-zero exit."""
        try:
            return self.probe(*args)
        except subprocess.CalledProcessError:
            return None

    @contextmanager
    def serving(self) -> Generator[None]:
        """Run a probe server here for the context, once it listens.

        It answers on every address of the namespace. It binds its UDP
        socket after its TCP ones: once that is bound, all answer.
        """
        server = self.spawn(
            sys.executable, "-m", "orbyt_tests.sandbox.netprobe", "serve"
        )
        try:
            until(
                lambda: self.run("ss", "-Hlun", f"sport = :{netprobe.PORT}"),
                timeout=DAEMON_READY_TIMEOUT,
                what=f"netprobe in {self.name}",
            )
            yield
        finally:
            server.terminate()
            server.wait()

    def start(self, daemon: Daemon, layout: Layout) -> subprocess.Popen[bytes]:
        """Start ``daemon`` in this namespace and wait until ready.

        State files live under this namespace's directory in ``layout``.
        The process terminates when the namespace context exits. Early
        exit during startup aborts setup immediately.
        """
        places = {"workdir": layout.namespace(self.name), "pki": layout.pki}
        command = tuple(argument.format(**places) for argument in daemon.command)
        started = self.spawn(*command)
        self._daemons.callback(started.wait)
        self._daemons.callback(started.terminate)

        def is_ready() -> bool:
            if (code := started.poll()) is not None:
                msg = f"{self.name}: {command[0]} exited with {code} while starting"
                raise RuntimeError(msg)
            if daemon.listening:
                return bool(self.run("ss", *daemon.listening).strip())
            if daemon.makes is not None:
                return Path(daemon.makes.format(**places)).exists()
            # Daemons without a readiness probe must stay alive across
            # the settle window; callers await service readiness later.
            try:
                started.wait(timeout=DAEMON_SETTLE)
            except subprocess.TimeoutExpired:
                return True
            return False

        until(
            is_ready,
            timeout=DAEMON_READY_TIMEOUT,
            every=0.1,
            what=f"{command[0]} ready in {self.name}",
        )
        return started

    @override
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Terminate daemons first, then kill the namespace holder."""
        try:
            self._daemons.close()
        finally:
            self._holder.kill()
            self._holder.wait()


class Network(AbstractContextManager["Network"]):
    """Sandbox topology built on context entry and torn down on exit."""

    def __init__(self, topology: Topology, workdir: Path) -> None:
        """Initialize sandbox state rooted at ``workdir``."""
        self.topology = topology
        self.layout = Layout(workdir)
        self._stack = ExitStack()
        self._namespaces: dict[str, Netns] = {}
        self._dhcp: dict[str, subprocess.Popen[bytes]] = {}

    def __getitem__(self, name: str) -> Netns:
        """Return namespace ``name``."""
        return self._namespaces[name]

    @override
    def __enter__(self) -> Self:
        """Create bridges, taps, and namespaces, then start services.

        If setup fails partway through, unwind already-started resources
        before propagating because ``__exit__`` does not run when
        ``__enter__`` raises.
        """
        try:
            self._isolate()
            ip("link", "set", "lo", "up")
            for bridge in self.topology.bridges:
                ip("link", "add", "name", bridge.name, "type", "bridge")
                if bridge.tap is not None:
                    ip("tuntap", "add", "dev", bridge.tap, "mode", "tap")
                    ip("link", "set", bridge.tap, "master", bridge.name, "up")
                ip("link", "set", bridge.name, "up")
                if bridge.address is not None:
                    ip("addr", "add", bridge.address, "dev", bridge.name)
            for namespace in self.topology.namespaces:
                self.add(namespace)
        except BaseException:
            self._stack.close()
            raise
        return self

    def _isolate(self) -> None:
        """Bind-mount sandbox accounts, hosts, and service configs.

        Inside the user namespace only UID 0 is mapped. Providing
        private ``/etc/passwd`` and ``/etc/group`` maps both ``root``
        and ``nobody`` to UID 0 with an isolated ``$HOME``, keeping
        privilege-dropping daemons (``rp-pppoe``) and dotfile readers
        (``pppd``) inside the sandbox. Masking ``/var/run/nscd`` blocks
        host account lookups, and a private ``/etc/hosts`` names the
        emulated internet servers.
        """
        etc = self.layout.etc
        home = self.layout.home
        home.mkdir(parents=True)
        etc.mkdir()
        (etc / "passwd").write_text(
            f"root:x:0:0::{home}:/bin/sh\nnobody:x:0:0::/var/empty:/bin/false\n",
            encoding="utf-8",
        )
        (etc / "group").write_text("root:x:0:\nnogroup:x:0:\n", encoding="utf-8")
        isp.configure(etc / "ppp", self.layout.namespace("isp"))
        internet.configure(self.layout)
        for name in ("passwd", "group", "ppp", "hosts"):
            process.run("mount", "--bind", etc / name, f"/etc/{name}")
        if Path("/var/run/nscd/socket").exists():
            process.run("mount", "-t", "tmpfs", "tmpfs", "/var/run/nscd")

    def add(self, namespace: Namespace) -> Netns:
        """Add ``namespace`` to the sandbox and start its daemons.

        On partial failure, started daemons and the namespace holder are
        torn down immediately along with its veth links.
        """
        self.layout.namespace(namespace.name).mkdir(parents=True, exist_ok=True)
        with ExitStack() as stack:
            netns = stack.enter_context(Netns(namespace.name))
            netns.run("ip", "link", "set", "lo", "up")
            if namespace.sysctls:
                netns.run("sysctl", "-qw", *namespace.sysctls)
            clients = [
                self._connect(netns, f"eth{index}", port)
                for index, port in enumerate(namespace.ports)
            ]
            for route in namespace.routes:
                netns.run("ip", "route", "add", *route.split())
            for daemon in namespace.daemons:
                netns.start(daemon, self.layout)
            self._stack.enter_context(stack.pop_all())
        self._namespaces[namespace.name] = netns
        if client := next(filter(None, clients), None):
            self._dhcp[namespace.name] = client
        return netns

    def _connect(
        self, netns: Netns, device: str, port: Port
    ) -> subprocess.Popen[bytes] | None:
        """Connect ``netns``'s ``device`` to ``port``'s bridge.

        Return the DHCP client of a port that leases its address.
        """
        outside = f"v{device[-1]}-{netns.name}"
        ip(
            "link",
            "add",
            outside,
            "type",
            "veth",
            "peer",
            "name",
            device,
            "netns",
            str(netns.pid),
        )
        ip("link", "set", outside, "master", port.bridge, "up")
        netns.run("ip", "link", "set", device, "up")
        for address in port.addresses:
            # Static IPv6 addresses skip duplicate address detection:
            # nothing else in the sandbox claims them, and the tests
            # need them at once.
            netns.run(
                "ip",
                "addr",
                "add",
                address,
                "dev",
                device,
                *(("nodad",) if ":" in address else ()),
            )
        if port.dhcp:
            # A lease is the client's service, which the tests await.
            client = (
                *("udhcpc", "-f", "-i", device, "-s", str(UDHCPC_SCRIPT), "-A", "3"),
                *("-x", f"hostname:{netns.name}"),
            )
            return netns.start(Daemon(client), self.layout)
        return None

    def renew(self, name: str) -> None:
        """Have a namespace's DHCP client renew its lease now.

        udhcpc renews on SIGUSR1.
        """
        self._dhcp[name].send_signal(signal.SIGUSR1)

    @override
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Stop daemons and namespaces; links vanish with them."""
        self._stack.close()
