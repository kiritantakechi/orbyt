"""Emulated PPPoE ISP between the router WAN and the emulated internet.

The ``isp`` namespace acts as the BRAS. ``rp-pppoe``'s ``pppoe-server``
runs in user-space PTY mode (requiring only ``ppp_generic`` and
``ppp_async`` on the host, never ``pppoe.ko``) and assigns each session
the next IPv4 address from its pool so every redial receives a distinct
address. ``pppd`` invokes four hook scripts (``isp-*.sh`` beside this
module) per session:

- ``ip-up`` and ``ip-down`` maintain a session registry with one file
  per ``pppd`` PID recording the PPP interface and assigned peer IP;
- ``ipv6-up`` starts ``radvd`` (WAN SLAAC prefix) and ``kea-dhcp6``
  (DHCPv6-PD delegated prefix), and ``ipv6-down`` stops both. IPv6
  prefixes stay fixed across redials while IPv4 addresses rotate.

Session state is keyed by ``pppd`` PID rather than interface name
because a redial can reuse an interface name while the prior session is
still tearing down.

``configure`` populates ``/etc/ppp`` and session environment settings,
which ``orbyt_tests.sandbox.net`` bind-mounts into the sandbox. Hook
scripts are configured only in ``pppoe-server-options`` so test-side
``pppd`` clients do not trigger them.
"""

import ipaddress
import os
import shlex
import signal
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.sandbox.net import Netns

# The account the router dials with; the image carries none (the config
# push writes the real one).
LOGIN = ("orbyt", "sandbox")
BRAS_ADDRESS = "192.0.2.1"
POOL_START = "192.0.2.64"
POOL_SIZE = 64
MTU = 1492
# The resolver the ISP hands out, served on the emulated internet.
RESOLVER = ("203.0.113.53", "2001:db8:ffff::53")
# SLAAC on every session's link, and the prefix delegated to the router.
WAN_PREFIX = "2001:db8:0:1::/64"
WAN_GATEWAY = "2001:db8:0:1::1"
DELEGATED_PREFIX = ipaddress.IPv6Network("2001:db8:100::/56")
SESSION_TIMEOUT = 60
# The ISP's pppd log, in its working directory.
PPPD_LOG = "pppd.log"
# What pppd runs of each session, isp-<name>.sh beside this module.
SCRIPTS = ("ip-up", "ip-down", "ipv6-up", "ipv6-down")


@dataclass(frozen=True, slots=True)
class Session:
    """A PPP session as the ISP sees it."""

    interface: str
    pid: int
    peer: str


class ISP:
    """The tests' handle on the ISP: its sessions, and hanging up."""

    def __init__(self, netns: Netns, workdir: Path) -> None:
        """Wrap the ``isp`` namespace.

        ``workdir`` is the one ``configure`` was given.
        """
        self.netns = netns
        self.registry = workdir / "sessions"
        self.log_file = workdir / PPPD_LOG

    def log(self, lines: int) -> str:
        """Return the last ``lines`` lines of the ISP's pppd log."""
        return "\n".join(
            self.log_file.read_text(encoding="utf-8", errors="replace").splitlines()[
                -lines:
            ]
        )

    def sessions(self) -> list[Session]:
        """Return the sessions whose IPCP is up."""
        found = []
        for entry in sorted(self.registry.iterdir()):
            if entry.suffix:
                continue
            # ip-down takes away the entry of a session that ends, which
            # may be after it was listed.
            with suppress(FileNotFoundError):
                interface, peer = entry.read_text(encoding="utf-8").split()
                found.append(Session(interface, int(entry.name), peer))
        return found

    def session(self, peer: str) -> Session:
        """Return the session that gave ``peer`` its address."""
        return until(
            lambda: next((s for s in self.sessions() if s.peer == peer), None),
            timeout=SESSION_TIMEOUT,
            every=0.5,
            what=f"session of the ISP's for {peer}",
            notes=lambda: [f"the ISP's sessions: {self.sessions()}"],
        )

    @contextmanager
    def blocking(self, destination: str) -> Generator[None]:
        """Refuse what the customers send to ``destination``.

        This is how an ISP that filters ``destination`` behaves.
        """
        first = ipaddress.IPv4Address(POOL_START)
        (pool,) = ipaddress.summarize_address_range(first, first + POOL_SIZE - 1)
        rule = ("from", str(pool), "to", destination, "prohibit")
        self.netns.run("ip", "rule", "add", *rule)
        try:
            yield
        finally:
            self.netns.run("ip", "rule", "del", *rule)

    def hang_up(self, session: Session) -> None:
        """End a session from the ISP side.

        pppd sends LCP terminate and PADT.
        """
        os.kill(session.pid, signal.SIGTERM)
        until(
            lambda: not (self.registry / str(session.pid)).exists(),
            timeout=SESSION_TIMEOUT,
            every=0.2,
            what=f"end of session {session}",
        )


def _script(name: str) -> Path:
    """Return the session script ``name``."""
    return Path(__file__).with_name(f"isp-{name}.sh")


def configure(etc: Path, workdir: Path) -> None:
    """Write the ISP's /etc/ppp to ``etc``, the rest to ``workdir``.

    The session scripts read what they need from ``workdir``'s
    isp.env, which pppd names them as their ipparam. pppd gives them a
    bare PATH: isp.env holds the test environment's.
    """
    etc.mkdir(parents=True)
    (workdir / "sessions").mkdir(parents=True)
    settings = {
        "PATH": os.environ["PATH"],
        "REGISTRY": workdir / "sessions",
        "SESSIONS": workdir,
        "WAN_GATEWAY": WAN_GATEWAY,
        "WAN_PREFIX": WAN_PREFIX,
        "DELEGATED_PREFIX": DELEGATED_PREFIX,
        "DELEGATED_NETWORK": DELEGATED_PREFIX.network_address,
        "DELEGATED_LENGTH": DELEGATED_PREFIX.prefixlen,
        "RESOLVER6": RESOLVER[1],
    }
    (workdir / "isp.env").write_text(
        "".join(
            f"export {name}={shlex.quote(str(value))}\n"
            for name, value in settings.items()
        ),
        encoding="utf-8",
    )
    (etc / "options").write_text("", encoding="utf-8")
    secrets = etc / "pap-secrets"
    secrets.write_text(f"{LOGIN[0]} * {LOGIN[1]} *\n", encoding="utf-8")
    secrets.chmod(0o600)
    (etc / "pppoe-server-options").write_text(
        "\n".join(
            (
                "# The ISP's side of every session (pppoe-server -O).",
                "require-pap",
                f"mtu {MTU}",
                f"mru {MTU}",
                f"ms-dns {RESOLVER[0]}",
                "lcp-echo-interval 5",
                "lcp-echo-failure 3",
                "noccp",
                "novj",
                "+ipv6",
                "debug",
                f"logfile {workdir / PPPD_LOG}",
                f"ipparam {workdir}",
                *(f"{name}-script {_script(name)}" for name in SCRIPTS),
                "",
            )
        ),
        encoding="utf-8",
    )
