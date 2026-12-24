"""The handler of the stand-ins that serve or record a directory.

A stand-in's server makes one for each request it gets
(``socketserver``), which so learns its directory by
``functools.partial(<handler>, root=<directory>)``.
"""

import socketserver
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import socket
    from pathlib import Path


class RootedHandler(socketserver.BaseRequestHandler):
    """A request's handler, with its stand-in's directory ``root``."""

    def __init__(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: tuple[str, int],
        server: socketserver.BaseServer,
        *,
        root: Path,
    ) -> None:
        """Handle ``request`` from or in ``root``."""
        self.root = root
        super().__init__(request, client_address, server)
