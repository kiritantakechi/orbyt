"""A stand-in for GitHub's Releases API on the emulated internet.

It answers what orbyt-sync asks, over HTTPS with the test CA's
certificate: a repository's newest stable release
(``/repos/<owner>/<repo>/releases/latest``), its releases newest first
(``/repos/<owner>/<repo>/releases``), and each asset redirected
(``302 Found``) from its ``browser_download_url``
(``/<owner>/<repo>/releases/download/<tag>/<asset>``, as on GitHub) to
``/objects/<owner>/<repo>/<tag>/<asset>``, from the store of
``orbyt_tests.sandbox.releases``. Like ``api.github.com``, API and
download requests without a ``User-Agent`` header answer ``403``. It
stands in for a proxy provider too, serving each subscription that
``orbyt_tests.sandbox.subscriptions`` offers at
``/subscriptions/<name>``. It runs as a daemon of the sandbox's inet
namespace (``python -m``).
"""

import argparse
import functools
import json
import threading
import time
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import TYPE_CHECKING, override

from orbyt_tests.model.data import JSONObject, read_json
from orbyt_tests.model.outputs import RELEASE_FILE, Release
from orbyt_tests.sandbox.pki import serve_https
from orbyt_tests.sandbox.releases import CUT, DOWNLOADS, PUBLISHED, REDIRECT
from orbyt_tests.sandbox.subscriptions import FETCHED_FROM, SUBSCRIPTIONS

if TYPE_CHECKING:
    import socket
    import socketserver

PORT = 443
CHUNK = 1 << 16
# Simulated upstream latency on subscription responses.
PROVIDER_DELAY = 0.1


@dataclass(frozen=True, slots=True)
class _Store:
    root: Path
    base: str
    lock: threading.Lock


def _releases(directory: Path, base: str) -> list[JSONObject]:
    """Return a repository's releases in API form, newest first."""
    found = []
    for release in directory.iterdir() if directory.is_dir() else ():
        if not (release / PUBLISHED).is_file():
            continue
        info = read_json(release / RELEASE_FILE, Release)
        found.append(
            {
                "tag_name": info.tag,
                "name": info.tag,
                "prerelease": info.prerelease,
                "draft": False,
                "body": info.notes,
                "published": float((release / PUBLISHED).read_text(encoding="utf-8")),
                "assets": [
                    {
                        "name": asset,
                        "size": (release / asset).stat().st_size,
                        "browser_download_url": (
                            f"{base}/download/{release.name}/{asset}"
                        ),
                    }
                    for asset in info.assets
                    if asset != RELEASE_FILE
                ],
            }
        )
    return sorted(found, key=lambda release: -release["published"])


class _Handler(BaseHTTPRequestHandler):
    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: socketserver.BaseServer,
        *,
        store: _Store,
    ) -> None:
        """Serve ``request`` against ``store``."""
        self.store = store
        super().__init__(request, client_address, server)

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Suppress HTTP access logs in test output."""

    def _json(self, value: object) -> None:
        body = json.dumps(value).encode()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _listed(self, owner: str, name: str) -> list[JSONObject]:
        return _releases(
            self.store.root / owner / name,
            f"{self.store.base}/{owner}/{name}/releases",
        )

    def do_GET(self) -> None:
        """Handle Releases API queries, downloads, and subscriptions."""
        root = self.store.root
        path = self.path.split("?", 1)[0].strip("/").split("/")
        if (
            path[:1] != ["subscriptions"]
            and not (self.headers.get("User-Agent") or "").strip()
        ):
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        match path:
            case ["repos", owner, name, "releases"]:
                self._json(self._listed(owner, name))
            case ["repos", owner, name, "releases", "latest"]:
                stable = [r for r in self._listed(owner, name) if not r["prerelease"]]
                if stable:
                    self._json(stable[0])
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
            case [owner, name, "releases", "download", tag, asset] if (
                root / owner / name / tag / asset
            ).is_file():
                release = root / owner / name / tag
                try:
                    location = (release / REDIRECT).read_text(encoding="utf-8").strip()
                except FileNotFoundError:
                    location = f"{self.store.base}/objects/{owner}/{name}/{tag}/{asset}"
                self._redirect(location)
            case ["objects", owner, name, tag, asset] if (
                root / owner / name / tag / asset
            ).is_file():
                release = root / owner / name / tag
                self._download(release / asset, release / CUT)
            case ["subscriptions", name]:
                self._subscription(root / SUBSCRIPTIONS / name)
            case _:
                self.send_error(HTTPStatus.NOT_FOUND)

    def _subscription(self, file: Path) -> None:
        """Serve subscription ``file`` and record the client address."""
        try:
            body = file.read_bytes()
        except FileNotFoundError:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        with (
            self.store.lock,
            file.with_name(f"{file.name}{FETCHED_FROM}").open(
                "a", encoding="utf-8"
            ) as record,
        ):
            record.write(f"{self.client_address[0]}\n")
        time.sleep(PROVIDER_DELAY)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _download(self, file: Path, cut_file: Path) -> None:
        with (
            self.store.lock,
            (file.parent / DOWNLOADS).open("a", encoding="utf-8") as record,
        ):
            record.write(f"{file.name}\n")
        size = file.stat().st_size
        try:
            limit = int(cut_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            limit = size
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        with file.open("rb") as source:
            remaining = min(size, limit)
            while remaining:
                chunk = source.read(min(CHUNK, remaining))
                self.wfile.write(chunk)
                remaining -= len(chunk)
        if limit < size:
            self.close_connection = True
            self.connection.close()


def serve(root: Path, address: str, name: str, certificate: Path, key: Path) -> None:
    """Serve the releases under ``root`` on ``address`` as ``name``."""
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()  # guards: DOWNLOADS and FETCHED_FROM log appends
    store = _Store(root=root, base=f"https://{name}", lock=lock)
    serve_https(
        (address, PORT), functools.partial(_Handler, store=store), certificate, key
    )


def main() -> None:
    """Command line: serve the releases of a directory."""
    parser = argparse.ArgumentParser(
        prog="releases", description=__doc__.splitlines()[0]
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("--address", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--certificate", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    serve(args.root, args.address, args.name, args.certificate, args.key)


if __name__ == "__main__":
    main()
