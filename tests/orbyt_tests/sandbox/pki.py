"""The sandbox's test CA and the emulated servers' certificate.

The certificate is the emulated internet's servers', which serve HTTPS
with it (``serve_https``).

One CA per sandbox, made with openssl: the emulated internet's servers
present its certificate, and the router (``orbyt_tests.device.trust``)
and the peers trust the CA for the length of the test session only (it
never enters the image, nor an upgrade's backup). The certificates are
valid from long before now: until the harness sets its clock, the
emulated router keeps its image's time, which lags the runner's, as a
router before NTP does.
"""

import ssl
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from typing import TYPE_CHECKING

from orbyt_tests.model import process

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from http.server import BaseHTTPRequestHandler
    from pathlib import Path

NOT_BEFORE = "20200101000000Z"
VALIDITY = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class Pki:
    """Where the CA and the servers' certificate are."""

    directory: Path

    @property
    def ca(self) -> Path:
        """The CA certificate, to trust."""
        return self.directory / "ca.crt"

    @property
    def trust(self) -> Path:
        """A directory holding only the CA certificate, for tools.

        It serves tools that read a directory of certificates. skopeo
        and podman's certs.d would take a key there for a client key.
        """
        return self.directory / "trust"

    @property
    def certificate(self) -> Path:
        """The servers' certificate."""
        return self.directory / "server.crt"

    @property
    def key(self) -> Path:
        """The servers' private key."""
        return self.directory / "server.key"


def _openssl(*args: str | Path) -> None:
    process.run("openssl", *args)


def issue(directory: Path, names: Sequence[str], addresses: Sequence[str]) -> Pki:
    """Create a CA in ``directory`` and a certificate for the hosts.

    The certificate covers ``names`` and ``addresses``.
    """
    directory.mkdir(parents=True)
    pki = Pki(directory)
    key = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes")
    not_after = f"{datetime.now(UTC) + VALIDITY:%Y%m%d%H%M%SZ}"
    validity = ("-not_before", NOT_BEFORE, "-not_after", not_after)
    _openssl(
        "req", "-x509", *key, "-keyout", directory / "ca.key", "-out", pki.ca,
        *validity, "-subj", "/CN=Orbyt test CA",
        "-addext", "basicConstraints=critical,CA:TRUE",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign",
    )  # fmt: skip
    alternatives = ",".join(
        [*(f"DNS:{n}" for n in names), *(f"IP:{a}" for a in addresses)]
    )
    extensions = directory / "server.ext"
    extensions.write_text(
        f"subjectAltName={alternatives}\nextendedKeyUsage=serverAuth\n",
        encoding="utf-8",
    )
    _openssl(
        "req", *key, "-keyout", pki.key, "-out", directory / "server.csr",
        "-subj", f"/CN={names[0]}",
    )  # fmt: skip
    _openssl(
        "x509", "-req", "-in", directory / "server.csr", "-CA", pki.ca,
        "-CAkey", directory / "ca.key", "-CAcreateserial", *validity,
        "-extfile", extensions, "-out", pki.certificate,
    )  # fmt: skip
    pki.trust.mkdir()
    (pki.trust / "ca.crt").write_bytes(pki.ca.read_bytes())
    return pki


def serve_https(
    address: tuple[str, int],
    handler: Callable[..., BaseHTTPRequestHandler],
    certificate: Path,
    key: Path,
    *,
    groups: str | None = None,
) -> None:
    """Serve ``handler`` on ``address`` over TLS until the process ends.

    The server presents ``certificate``, its key ``key``, and agrees on
    a key exchange of ``groups`` alone when given (OpenSSL's list form),
    else of OpenSSL's defaults. Each handshake runs in its request's
    thread, on the first read (OpenSSL negotiates there), not in accept:
    a client that connects ahead and sends nothing yet, as a proxy's
    connection pool does, would otherwise hold up every client behind
    it.
    """
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certificate, key)
    if groups is not None:
        context.set_groups(groups)
    with ThreadingHTTPServer(address, handler) as server:
        server.socket = context.wrap_socket(
            server.socket, server_side=True, do_handshake_on_connect=False
        )
        server.serve_forever()
