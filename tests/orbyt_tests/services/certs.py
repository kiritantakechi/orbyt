"""A certificate from the sandbox's ACME CA (acme-certificates D8, D9).

The image presets no certificate: the tests write the one the config
push's template holds, by DNS-01 at the stand-in for Cloudflare
(``orbyt_tests.sandbox.cloudflare``, dynamic DNS's account and token)
from Pebble (``orbyt_tests.sandbox.acme``), and the two templates
``docs/services.md`` gives beside it: the web server on the
certificate's links, and the LAN's record for its name.
"""

import subprocess
from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING, cast

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.internet import ACME_DIRECTORY
from orbyt_tests.services import config
from orbyt_tests.services.ddns import SECRET, ZONE

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.cloudflare import Request
    from orbyt_tests.sandbox.netprobe import Seen
    from orbyt_tests.services.online import Online

NAME = f"router.{ZONE}"
ADDRESS = f"admin@{ZONE}"
# The template's certificate, and the challenge's record for its name.
CERTIFICATE = "router"
CHALLENGE = f"_acme-challenge.{NAME}"
SERVICE = "acme"
# The web server's service, which serves the certificate.
WEB_SERVICE = "uhttpd"
CONFIG = "/etc/config/acme"
# acme.sh's state for the certificate, and the links the wrapper makes
# to it, which the web server is configured for.
STATE = f"/etc/acme/{NAME}_ecc"
# Where acme.sh keeps what it knows of the certificate, the time of its
# next renewal among it.
STATE_CONFIG = f"{STATE}/{NAME}.conf"
# acme.sh's accounts, one directory for each CA.
ACCOUNTS = "/etc/acme/ca"
LINKS = "/etc/ssl/acme"
FULLCHAIN = f"{LINKS}/{NAME}.fullchain.crt"
KEY = f"{LINKS}/{NAME}.key"
HOOK = "/usr/lib/acme/hook"
# The nightly cron line's command.
RENEW = "/etc/init.d/acme renew"
# An issuance under emulation: the account, the order, the record and
# its wait, the validation and the download.
ISSUE_TIMEOUT = 300
# uhttpd reloads five seconds after the wrapper's event.
SERVE_TIMEOUT = 60
# The web interface's page, or its refusal of a request without a
# session: either is LuCI answering.
ANSWERS = frozenset({HTTPStatus.OK, HTTPStatus.FORBIDDEN})
# The two options only the sandbox needs: its CA in place of Let's
# Encrypt, and a wait in place of acme.sh's own look at public
# DNS-over-HTTPS resolvers, which the sandbox has none of.
SANDBOX = (
    f"set acme.{CERTIFICATE}.acme_server='{ACME_DIRECTORY}'",
    f"set acme.{CERTIFICATE}.dns_wait='2'",
)
# The web server on the certificate's links, and the certificate's name
# answered with the router's LAN address, as docs/services.md gives
# them.
WEB_SERVER = (
    f"set uhttpd.main.cert='{FULLCHAIN}'",
    f"set uhttpd.main.key='{KEY}'",
)


def lan_record(address: str) -> tuple[str, ...]:
    """Return the LAN's record of the certificate's name."""
    return (
        "set dhcp.router=domain",
        f"set dhcp.router.name='{NAME}'",
        f"set dhcp.router.ip='{address}'",
    )


def named(template: str) -> str:
    """Return the push's template as an operator fills it in.

    The account's address and the certificate's name are given, the
    certificate is on, and the sandbox's two options follow.
    """
    filled = (
        template.replace("you@example.com", ADDRESS)
        .replace("router.example.com", NAME)
        .replace("enabled='0'", "enabled='1'")
    )
    if filled.count("enabled='1'") != 1 or NAME not in filled:
        msg = f"the template holds another certificate than {CERTIFICATE}"
        raise LookupError(msg)
    return filled + "".join(f"{line}\n" for line in SANDBOX)


def batch(token: str, *more: str) -> str:
    """Return the certificate's uci batch, as the push writes it.

    It is the skeleton's template, filled in (``named``) with ``token``
    as the secret, the one dynamic DNS takes, and ``more`` lines after
    it.
    """
    return config.batch(named(config.skeleton(SERVICE)), {SECRET: token}, *more)


def is_running(router: Router) -> bool:
    """Return whether an issuance or renewal runs."""
    return router.returncode(f"pgrep -f {HOOK} >/dev/null") == 0


def serial(router: Router) -> str:
    """Return the serial of the certificate the links lead to."""
    shown = router.run(f"openssl x509 -in {FULLCHAIN} -noout -serial")
    return shown.strip().removeprefix("serial=")


def is_issued(router: Router) -> bool:
    """Return whether the links lead to a certificate, no run on."""
    return router.returncode(
        f"[ -L {FULLCHAIN} ] && [ -L {KEY} ] && [ -s {FULLCHAIN} ]"
    ) == 0 and not is_running(router)


@dataclass(frozen=True, slots=True)
class Certs:
    """The certificate on the online router, its CA and its account."""

    online: Online
    # The stand-in's account, and the root Pebble issues under.
    root: Path
    authority: Path
    # The certificates the router had before any was configured.
    preset: tuple[str, ...]
    # What a LAN client saw with the web server configured and no
    # certificate issued yet: the status of a GET over HTTP, and the TLS
    # probe's answer.
    before: tuple[int, Seen]
    # What the first issuance asked of Cloudflare.
    asked: tuple[Request, ...]

    @property
    def router(self) -> Router:
        """The router the certificate is on."""
        return self.online.router

    def http(self) -> int:
        """Return the status a LAN client gets from LuCI over HTTP."""
        shown = self.online.client().run(
            "curl",
            "--silent",
            *("--output", "/dev/null"),
            *("--write-out", "%{http_code}"),
            f"http://{self.router.address}/",
        )
        return int(shown)

    def wait_answering(self) -> int:
        """Wait until LuCI answers over HTTP anew; return the status.

        The web server's init script writes the certificate the links
        lack, and procd then starts the server anew with it: until the
        new server listens, a client's connection is refused.
        """

        def answered() -> int | None:
            servers = self.router.instances(WEB_SERVICE).values()
            if not any(
                server.pid is not None and FULLCHAIN in server.command
                for server in servers
            ):
                return None
            try:
                return self.http()
            except subprocess.CalledProcessError:
                return None

        return until(
            answered,
            timeout=SERVE_TIMEOUT,
            what="the web interface answering on its new configuration",
            notes=lambda: [self.router.log(WEB_SERVICE)],
        )

    def served(self) -> Seen:
        """Return what a LAN client sees of LuCI over HTTPS by the name.

        It verifies the certificate against Pebble's root alone.
        """
        return self.online.client().probe(
            "tls",
            self.router.address,
            *("--name", NAME),
            *("--root", str(self.authority)),
        )

    def wait_issued(self) -> None:
        """Wait until the certificate is issued and linked."""
        until(
            lambda: is_issued(self.router),
            timeout=ISSUE_TIMEOUT,
            what="certificate issued and linked",
            notes=lambda: [
                self.router.log(SERVICE),
                f"asked: {cloudflare.requests(self.root)}",
            ],
        )

    def wait_served(self, number: str | None = None) -> None:
        """Wait until a LAN client is served the certificate.

        ``number`` is its serial, the links' certificate's if not given.
        """
        wanted = int(number or serial(self.router), 16)
        until(
            lambda: (
                (seen := self.served())["verified"] is True
                and int(cast("str", seen["serial"]), 16) == wanted
            ),
            timeout=SERVE_TIMEOUT,
            what=f"certificate {wanted:X} served to the LAN",
            notes=lambda: [f"served: {self.served()}"],
        )

    def run(self) -> None:
        """Run the nightly check now, and wait until it is over."""
        self.router.run(f"{RENEW} >/dev/null")
        until(lambda: is_running(self.router), timeout=30, what="check started")
        until(
            lambda: not is_running(self.router),
            timeout=ISSUE_TIMEOUT,
            what="check over",
            notes=lambda: [self.router.log(SERVICE)],
        )
