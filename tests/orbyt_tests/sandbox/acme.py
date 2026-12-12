"""The emulated internet's ACME certificate authority, Pebble.

Let's Encrypt's test server (``orbyt_tests.sandbox.internet`` configures
it, ``orbyt_tests.sandbox.net`` runs it): it serves ACME over HTTPS with
the sandbox CA's certificate, validates DNS-01 challenges over the ISP's
resolver, and issues under a root of its own, new at every start, which
its management interface gives.
"""

from typing import TYPE_CHECKING

from orbyt_tests.sandbox.internet import ACME, ACME_MANAGEMENT_PORT

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.sandbox.net import Network

MANAGEMENT = f"https://{ACME[0]}:{ACME_MANAGEMENT_PORT}"
ROOT = "pebble-root.pem"


def root(network: Network) -> Path:
    """Return the file of the root the authority issues under.

    It is read from the authority and written beside the sandbox CA.
    """
    pem = network["inet"].run(
        "curl",
        "--silent",
        "--fail",
        *("--cacert", str(network.layout.pki.ca)),
        f"{MANAGEMENT}/roots/0",
    )
    file = network.layout.pki.directory / ROOT
    file.write_text(pem, encoding="utf-8")
    return file
