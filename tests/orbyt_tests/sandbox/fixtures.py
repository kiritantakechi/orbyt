"""The fixtures of the network around the board (module-boundaries D6).

The sandbox's namespaces and bridges around the emulated board, the
emulated ISP, the test app image in the emulated internet's registry,
and the signed build's package repository on the runner's LAN address.
"""

import functools
import threading
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, override

import pytest

from orbyt_tests.sandbox.internet import REGISTRY
from orbyt_tests.sandbox.isp import ISP
from orbyt_tests.sandbox.net import Network
from orbyt_tests.sandbox.oci import IMAGE, TAG, extract_root, image_layout, push
from orbyt_tests.sandbox.topology import RUNNER_ADDRESS, topology

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.model.boards import Board


class _QuietHandler(SimpleHTTPRequestHandler):
    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output free of access logs."""


@pytest.fixture(scope="session")
def network(
    board: Board, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Network]:
    """Build the sandbox topology around the emulated board."""
    with Network(topology(board), tmp_path_factory.mktemp("net")) as sandbox:
        yield sandbox


@pytest.fixture(scope="session")
def isp(network: Network) -> ISP:
    """Return the handle on the emulated ISP's sessions."""
    return ISP(network["isp"], network.layout.namespace("isp"))


@pytest.fixture(scope="session")
def firmware_root(
    emulation_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    """Return slot A's root filesystem of the factory disk."""
    return extract_root(
        emulation_dir / "disk.raw", tmp_path_factory.mktemp("firmware") / "root"
    )


@pytest.fixture(scope="session")
def app_image(
    network: Network, firmware_root: Path, tmp_path_factory: pytest.TempPathFactory
) -> str:
    """Push the app image to the emulated registry; return its ref."""
    layout = image_layout(firmware_root, tmp_path_factory.mktemp("oci") / "layout")
    reference = f"{REGISTRY[0]}/{IMAGE}:{TAG}"
    push(network["inet"], layout, TAG, reference, network.layout)
    return reference


@pytest.fixture
def fresh_image(network: Network, firmware_root: Path, tmp_path: Path) -> str:
    """Push an app image no router holds a layer of; return its ref."""
    stamp = uuid.uuid4().hex
    layout = image_layout(firmware_root, tmp_path / "layout", stamp, stamp)
    reference = f"{REGISTRY[0]}/{IMAGE}:{stamp}"
    push(network["inet"], layout, stamp, reference, network.layout)
    return reference


@pytest.fixture(scope="session")
def repository(signed_repo: Path, network: Network) -> Iterator[str]:
    """Serve the build's signed packages on the runner's LAN address.

    Yield the base URL.
    """
    del network  # requested for the runner's LAN address
    handler = functools.partial(_QuietHandler, directory=str(signed_repo))
    with ThreadingHTTPServer((RUNNER_ADDRESS, 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://{RUNNER_ADDRESS}:{server.server_address[1]}"
        server.shutdown()
