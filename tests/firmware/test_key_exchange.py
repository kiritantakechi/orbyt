"""firmware/key-exchange: post-quantum key exchange, one TLS library.

The router's TLS is OpenSSL's, as server and as client, and its SSH
server takes ML-KEM. Each test offers or accepts the post-quantum
exchange alone, so that a classical one cannot stand in for it.
"""

import socket
import ssl
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.internet import RELEASES

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.services.datapath import Online

CAPABILITY = "firmware/key-exchange"
# TLS's hybrid of X25519 and ML-KEM-768, and SSH's two post-quantum
# exchanges, each a hybrid with X25519.
HYBRID_GROUP = "X25519MLKEM768"
SSH_EXCHANGES = ("mlkem768x25519-sha256", "sntrup761x25519-sha512")
WEB_PORT = 443
# A port of the Releases stand-in's address that nothing else serves.
HYBRID_PORT = 8443
TIMEOUT = 30


def _installed(router: Router) -> list[str]:
    return router.run("apk info").split()


@pytest.fixture
def hybrid_only(trusted_ca: Online) -> Iterator[str]:
    """Serve HTTPS that takes X25519MLKEM768 alone; yield its URL.

    openssl's test server, on the emulated internet, with the
    certificate of its servers, answers a ``GET`` with a page of what
    the handshake agreed.
    """
    network = trusted_ca.network
    pki = network.layout.pki
    inet = network["inet"]
    server = inet.spawn(
        *("openssl", "s_server", "-www", "-tls1_3"),
        *("-accept", f"{RELEASES[1]}:{HYBRID_PORT}"),
        *("-cert", str(pki.certificate), "-key", str(pki.key)),
        *("-groups", HYBRID_GROUP),
        stdout=subprocess.DEVNULL,
    )
    try:
        until(
            lambda: inet.run("ss", "-Hltn", f"sport = :{HYBRID_PORT}").strip(),
            timeout=TIMEOUT,
            what="openssl's server listening",
        )
        yield f"https://{RELEASES[0]}:{HYBRID_PORT}/"
    finally:
        server.terminate()
        server.wait()


@spec(CAPABILITY, "One TLS library", "List the TLS packages")
def test_openssl_is_the_only_tls_library(router: Router) -> None:
    installed = _installed(router)
    assert [name for name in installed if "mbedtls" in name] == []
    for package in ("libustream-openssl", "apk-openssl", "libopenssl"):
        assert any(name.startswith(package) for name in installed), package
    # libcurl is one package whatever its backend: curl names it.
    assert " OpenSSL/3." in router.run("curl --version").splitlines()[0]


@spec(
    CAPABILITY,
    "Hybrid post-quantum key exchange over TLS",
    "A browser that offers ML-KEM",
)
def test_the_web_interface_takes_ml_kem(router: Router) -> None:
    # The certificate is the one the router signed itself at its first
    # boot: the exchange is what is tested, not the name.
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_groups(HYBRID_GROUP)
    with (
        socket.create_connection((router.address, WEB_PORT), timeout=TIMEOUT) as raw,
        context.wrap_socket(raw) as secured,
    ):
        assert secured.version() == "TLSv1.3"
        assert secured.group() == HYBRID_GROUP


@spec(
    CAPABILITY,
    "Hybrid post-quantum key exchange over SSH",
    "An SSH client that offers a post-quantum exchange alone",
)
def test_ssh_takes_ml_kem_and_sntrup(router: Router) -> None:
    for exchange in SSH_EXCHANGES:
        assert router.reachable(TIMEOUT, key_exchange=exchange), exchange


# Last: it dials in, and the module then keeps the router.
@spec(
    CAPABILITY,
    "Hybrid post-quantum key exchange over TLS",
    "A server that takes ML-KEM alone",
)
def test_the_router_s_clients_offer_ml_kem(
    trusted_ca: Online, hybrid_only: str
) -> None:
    router = trusted_ca.router
    # The server's page names the groups the two ends share; its first
    # line, the server's command, names the group too.
    shared = f"Shared groups: {HYBRID_GROUP}\n"
    fetched = router.run(f"uclient-fetch -q -T {TIMEOUT} -O - {hybrid_only}")
    assert shared in fetched, fetched
    curled = router.run(f"curl -sS --max-time {TIMEOUT} {hybrid_only}")
    assert shared in curled, curled
