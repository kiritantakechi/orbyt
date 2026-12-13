"""A web server on the emulated internet that takes one key exchange.

It serves HTTPS with the test CA's certificate, agrees on the groups it
is given and no other, and answers each ``GET`` with the name of the
group its handshake agreed on, so that a client that fetches the page
has offered that group. It runs in the sandbox's inet namespace
(``python -m``).
"""

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import TYPE_CHECKING, cast, override

from orbyt_tests.sandbox.pki import serve_https

if TYPE_CHECKING:
    import ssl


class _Handler(BaseHTTPRequestHandler):
    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output free of access logs."""

    def do_GET(self) -> None:
        """Answer with the group the handshake agreed on."""
        connection = cast("ssl.SSLSocket", self.connection)
        body = f"{connection.group()}\n".encode()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    """Command line: serve on an address and port with some groups."""
    parser = argparse.ArgumentParser(
        prog="group_echo", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--address", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--groups", required=True)
    parser.add_argument("--certificate", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    serve_https(
        (args.address, args.port),
        _Handler,
        args.certificate,
        args.key,
        groups=args.groups,
    )


if __name__ == "__main__":
    main()
