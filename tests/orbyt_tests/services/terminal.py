"""The web terminal, ttyd, on the router.

Its instances as procd runs them, a session from a LAN client as a
browser holds one, and a TLS instance with a pair the web server shares,
as an operator sets one up with an ACME certificate
(``docs/services.md``).
"""

import json
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.sandbox.netprobe import Seen
    from orbyt_tests.services.datapath import Online

SERVICE = "ttyd"
# The package's instance, and the one a test adds for TLS.
PORT = 7681
TLS_PORT = 7682
TLS_INSTANCE = f"{SERVICE}.tls"
HTTPS_PORT = 443
# The name the test's certificate holds, and where its pair is.
NAME = "router.terminal.test"
PAIR = ("/etc/ssl/terminal-test.crt", "/etc/ssl/terminal-test.key")
# What BusyBox's login asks, and the start of root's prompt.
LOGIN = "login:"
ASKED = "Password:"
REFUSED = "Login incorrect"
PROMPT = "root@"
# A line whose output its own echo does not hold: the user's id, and a
# sum the shell works out.
WHOAMI = "echo uid-$(id -u)-$((40 + 2))"
ROOT = "uid-0-42"
# How long a session may take, the shell's start under emulation in it,
# and how long the server may take to be there again.
SESSION_TIMEOUT = 90.0
SERVED_TIMEOUT = 120
LIST = f'ubus call service list \'{{"name":"{SERVICE}"}}\''
ACME_RENEWED = 'ubus call service event \'{"type":"acme.renew","data":{}}\''


def instances(router: Router) -> dict[int, int]:
    """Return the running instances' process ids, by their ports."""
    listed = json.loads(router.run(LIST)).get(SERVICE, {}).get("instances", {})
    found = {}
    for instance in cast("dict[str, dict[str, object]]", listed).values():
        if not instance.get("running"):
            continue
        command = cast("list[str]", instance["command"])
        port = int(command[command.index("-p") + 1]) if "-p" in command else PORT
        found[port] = cast("int", instance["pid"])
    return found


def session(
    client: Netns,
    address: str,
    typed: Sequence[tuple[str, str]],
    reached: str,
    *,
    port: int = PORT,
) -> Seen:
    """Hold a session from ``client``; return what the probe saw.

    Each of ``typed`` is a text to wait for and the line to type then;
    the session ends once ``reached`` has been printed.
    """
    steps = [arg for step in typed for arg in ("--type", *step)]
    return client.probe(
        *("terminal", address, "--port", str(port)),
        *steps,
        *("--until", reached, "--timeout", str(SESSION_TIMEOUT)),
        timeout=SESSION_TIMEOUT + 30,
    )


def wait_served(online: Online, *, port: int = PORT, old: int | None = None) -> None:
    """Wait until a LAN client gets the login prompt of a session.

    With ``old``, the instance is a process other than that one.
    """

    def served() -> bool:
        pid = instances(online.router).get(port)
        if pid is None or pid == old:
            return False
        try:
            seen = session(online.client(), online.router.address, (), LOGIN, port=port)
        except subprocess.CalledProcessError:
            return False
        return seen["session"] == "reached"

    until(
        served,
        timeout=SERVED_TIMEOUT,
        what=f"the terminal served at port {port}",
        notes=lambda: [online.router.run(f"logread -e {SERVICE} | tail -n 20")],
    )


@dataclass(frozen=True, slots=True)
class Pair:
    """A certificate and key on the router, which the test made."""

    router: Router
    workdir: Path

    def make(self) -> Path:
        """Sign a new pair for NAME; return the certificate, here."""
        certificate, key = PAIR
        self.router.run(
            "openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1"
            f" -sha256 -nodes -days 30 -subj /CN={NAME}"
            f" -addext subjectAltName=DNS:{NAME}"
            f" -keyout {key}.new -out {certificate}.new 2>/dev/null"
            f" && chmod 600 {key}.new && mv {key}.new {key}"
            f" && mv {certificate}.new {certificate}"
        )
        text = self.router.run(f"cat {certificate}")
        local = self.workdir / f"terminal-{abs(hash(text))}.crt"
        local.write_text(text + "\n")
        return local

    def remove(self) -> None:
        """Remove the pair from the router."""
        self.router.run(f"rm -f {' '.join(PAIR)}")


def served_certificate(online: Online, port: int, root: Path) -> Seen:
    """Return what a LAN client sees of the certificate at ``port``."""
    return online.client().probe(
        "tls",
        online.router.address,
        *("--port", str(port)),
        *("--name", NAME),
        *("--root", str(root)),
    )
