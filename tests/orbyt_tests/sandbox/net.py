"""The rootless network sandbox around the emulator.

``scripts/test.sh`` starts pytest inside ``unshare --user
--map-root-user --net --mount`` (r4s-build-foundation D14), so
everything here runs as root of a private user namespace and changes
nothing on the host. ``Network`` builds a topology (``topology``) and
takes it down.

A namespace is held by a ``sleep`` process started with ``unshare
--net``; commands enter it with ``nsenter``, each with a mount namespace
of its own whose /sys is the namespace's sysfs, as ``ip netns exec``
gives one. No named namespaces, so no /run/netns and no real root are
needed.
"""

import json
import signal
import subprocess
import sys
from contextlib import AbstractContextManager, ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast, override

from orbyt_tests.model import process
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import internet, isp, netprobe
from orbyt_tests.sandbox.layout import Layout
from orbyt_tests.sandbox.topology import Daemon, Namespace, Port, Topology

if TYPE_CHECKING:
    from types import TracebackType

UDHCPC_SCRIPT = Path(__file__).with_name("udhcpc.sh")
# How long a daemon may take to be ready, and how long one with no
# readiness of its own must run to count as started.
DAEMON_READY_TIMEOUT = 30
DAEMON_SETTLE = 0.5
# How long a new namespace's holder may take to unshare.
NAMESPACE_TIMEOUT = 5
# What a command in a namespace runs under: a mount namespace of its own
# with the namespace's sysfs on /sys, so that /sys/class/net lists the
# namespace's links (wireguard-go's multiqueue TUN, tailscaled's, opens
# its queues there). The command keeps the process, so a signal to it
# reaches the command.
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
    """Run ``ip`` in the sandbox's own namespace; return its output."""
    return process.run("ip", *args)


class Netns(AbstractContextManager["Netns"]):
    """A network namespace held open by a sleeping process."""

    def __init__(self, name: str) -> None:
        """Create the namespace; it lives until the context exits."""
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
            # What a setup starts, it ends when it fails
            # (test-hygiene D3).
            self._holder.kill()
            self._holder.wait()
            raise

    @property
    def path(self) -> str:
        """The namespace file of the holder process."""
        return f"/proc/{self._holder.pid}/ns/net"

    @property
    def pid(self) -> int:
        """The holder process's pid.

        ``ip link set ... netns <pid>`` moves links here.
        """
        return self._holder.pid

    def argv(self, *command: str) -> list[str]:
        """Prefix a command line to run it inside this namespace."""
        return ["nsenter", f"--net={self.path}", "--", *OWN_SYSFS, *command]

    def run(self, *command: str, timeout: float = 30) -> str:
        """Run a command inside the namespace; return its output.

        A failure carries the command's output and the namespace's name.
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
        """Start a long-running command inside the namespace.

        ``stdin`` and ``stdout`` may be, e.g., PIPE.
        """
        return subprocess.Popen(self.argv(*command), stdin=stdin, stdout=stdout)

    def probe(self, *args: str, timeout: float = 30) -> netprobe.Seen:
        """Run a netprobe client in the namespace; return its output."""
        output = self.run(
            sys.executable, "-m", "orbyt_tests.sandbox.netprobe", *args, timeout=timeout
        )
        return cast("netprobe.Seen", json.loads(output))

    def try_probe(self, *args: str) -> netprobe.Seen | None:
        """Return what a netprobe client saw, None without an answer."""
        try:
            return self.probe(*args)
        except subprocess.CalledProcessError:
            return None

    def start(self, daemon: Daemon, layout: Layout) -> subprocess.Popen[bytes]:
        """Start ``daemon`` here; return it once it is ready.

        Its files are in the namespace's directory of ``layout``. It
        runs until the namespace's context exits. A daemon that exits
        while it starts fails the setup at once; its output is the test
        run's.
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
            # Its service, the tests await themselves.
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
        """Stop the daemons, then the holder.

        The namespace disappears with the holder.
        """
        try:
            self._daemons.close()
        finally:
            self._holder.kill()
            self._holder.wait()


class Network(AbstractContextManager["Network"]):
    """The sandbox topology, built on entry and torn down on exit."""

    def __init__(self, topology: Topology, workdir: Path) -> None:
        """Remember what to build.

        ``workdir`` holds the sandbox's files, as ``layout`` lays out.
        """
        self.topology = topology
        self.layout = Layout(workdir)
        self._stack = ExitStack()
        self._namespaces: dict[str, Netns] = {}
        self._dhcp: dict[str, subprocess.Popen[bytes]] = {}

    def __getitem__(self, name: str) -> Netns:
        """Return a namespace of the topology by name."""
        return self._namespaces[name]

    @override
    def __enter__(self) -> Self:
        """Create bridges, taps and namespaces, then start services.

        The services are the DHCP clients and the daemons. A setup that
        fails halfway stops what it started before it fails: Python
        calls no ``__exit__`` for an ``__enter__`` that raised
        (test-hygiene D3).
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
        """Give the sandbox its own accounts, hosts and service setup.

        The setup covers the ISP's /etc/ppp and the servers'.

        The sandbox has one uid, 0, which is the invoking user outside.
        Its own passwd and group make every account that uid, with a
        private home: daemons that switch to an account (rp-pppoe drops
        to nobody) or read a dotfile (pppd reads ~/.ppprc) stay inside
        the sandbox. The host's name service cache would answer with the
        host's accounts, so its socket is hidden. Its own hosts file
        names the emulated internet's servers.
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
        """Add a namespace to the running sandbox.

        It lives as long as the sandbox. A namespace that fails to come
        up takes its daemons and itself down again (test-hygiene D3);
        its links go with it.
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
