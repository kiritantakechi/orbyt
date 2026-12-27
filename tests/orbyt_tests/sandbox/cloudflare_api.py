"""Stand-in for the Cloudflare v4 API on the emulated internet.

Serves the endpoints used by ``ddns-scripts`` and ``acme.sh``
(``dns_cf``) over HTTPS under ``/client/v4`` using the sandbox CA:
- ``GET /zones?name=``
- ``GET /zones/<zone>/dns_records?name=&type=&content=``
- ``POST /zones/<zone>/dns_records``
- ``GET /zones/<zone>/dns_records/<record>``
- ``PATCH /zones/<zone>/dns_records/<record>``
- ``DELETE /zones/<zone>/dns_records/<record>``

State is backed by ``orbyt_tests.sandbox.cloudflare``. Requests missing
the account bearer token receive Cloudflare's authentication error. Runs
as a daemon inside the sandbox ``inet`` namespace (``python -m``).
"""

import argparse
import functools
import json
import threading
import time
import uuid
from collections.abc import Mapping
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import TYPE_CHECKING, override
from urllib.parse import parse_qs, urlsplit

from pydantic import ValidationError

from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.cloudflare import Account, Record, Request, Zone
from orbyt_tests.sandbox.pki import serve_https
from orbyt_tests.sandbox.rooted import RootedHandler

if TYPE_CHECKING:
    import socket
    import socketserver

PORT = 443
BASE = ("client", "v4")
BEARER = "Bearer "
# Poll interval while a request is held by cloudflare.held().
HELD_STEP = 0.05


def _shown(zone: Zone, record: Record) -> dict[str, object]:
    """Return ``record`` formatted as a Cloudflare API object."""
    return {
        "id": record.id,
        "zone_id": zone.id,
        "zone_name": zone.name,
        "name": record.name,
        "type": record.type,
        "content": record.content,
        "proxied": record.proxied,
        "ttl": 1,
    }


def _split(path: str) -> tuple[bool, list[str]]:
    """Return whether ``path`` starts with ``BASE`` and its tail."""
    parts = path.strip("/").split("/")
    return tuple(parts[: len(BASE)]) == BASE, parts[len(BASE) :]


class _Handler(RootedHandler, BaseHTTPRequestHandler):
    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: socketserver.BaseServer,
        *,
        root: Path,
        lock: threading.Lock,
    ) -> None:
        """Handle ``request`` under ``root`` serialized by ``lock``."""
        self._lock = lock
        super().__init__(request, client_address, server, root=root)

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Suppress HTTP access logs in test output."""

    def _answer(self, status: HTTPStatus, document: Mapping[str, object]) -> None:
        # Cloudflare emits compact JSON without spaces; client regexes
        # in ddns-scripts and dns_cf match that exact layout.
        body = json.dumps(document, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _result(self, result: object) -> None:
        document: dict[str, object] = {
            "success": True,
            "errors": [],
            "messages": [],
            "result": result,
        }
        if isinstance(result, list):
            # dns_cf inspects result_info.count on list responses.
            document["result_info"] = {
                "page": 1,
                "per_page": 100,
                "count": len(result),
                "total_count": len(result),
            }
        self._answer(HTTPStatus.OK, document)

    def _error(self, status: HTTPStatus, code: int, message: str) -> None:
        self._answer(
            status,
            {
                "success": False,
                "errors": [{"code": code, "message": message}],
                "messages": [],
                "result": None,
            },
        )

    def _body(self) -> dict[str, object] | None:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return None
        try:
            sent: object = json.loads(self.rfile.read(length))
        except ValueError:
            return None
        if not isinstance(sent, Mapping):
            return None
        return {str(name): value for name, value in sent.items()}

    def _logged(self) -> Request:
        """Log the request, wait out any hold, and return it."""
        authorization = self.headers.get("Authorization") or ""
        request = Request(
            method=self.command,
            path=self.path,
            token=authorization.removeprefix(BEARER)
            if authorization.startswith(BEARER)
            else "",
            body=self._body(),
        )
        with (
            self._lock,
            (self.root / cloudflare.REQUESTS).open("a", encoding="utf-8") as log,
        ):
            log.write(request.model_dump_json() + "\n")
        while (self.root / cloudflare.HOLD).exists():
            time.sleep(HELD_STEP)
        return request

    def _account(self) -> Account | None:
        with self._lock:
            try:
                return cloudflare.account(self.root)
            except FileNotFoundError:
                return None

    def _serve(self) -> None:
        request = self._logged()
        state = self._account()
        if state is None or request.token != state.token:
            self._error(HTTPStatus.FORBIDDEN, 9109, "Invalid access token")
            return
        url = urlsplit(self.path)
        query = {name: values[-1] for name, values in parse_qs(url.query).items()}
        base, rest = _split(url.path)
        match (self.command, *rest) if base else ():
            case ["GET", "zones"]:
                self._result(
                    [
                        {"id": zone.id, "name": zone.name}
                        for zone in state.zones
                        if query.get("name") in {None, zone.name}
                    ]
                )
            case ["GET", "zones", zone_id, "dns_records"]:
                self._records(state, zone_id, query)
            case ["POST", "zones", zone_id, "dns_records"]:
                self._create(zone_id, request.body or {})
            case ["DELETE", "zones", zone_id, "dns_records", record_id]:
                self._delete(zone_id, record_id)
            case ["GET", "zones", zone_id, "dns_records", record_id]:
                self._record(zone_id, record_id, None)
            case ["PATCH", "zones", zone_id, "dns_records", record_id]:
                self._record(zone_id, record_id, request.body or {})
            case _:
                self._error(HTTPStatus.NOT_FOUND, 7003, "Could not route the request")

    @staticmethod
    def _zone(state: Account, zone_id: str) -> Zone | None:
        return next((zone for zone in state.zones if zone.id == zone_id), None)

    def _records(self, state: Account, zone_id: str, query: Mapping[str, str]) -> None:
        zone = self._zone(state, zone_id)
        if zone is None:
            self._error(HTTPStatus.NOT_FOUND, 7003, "Could not route the request")
            return
        self._result(
            [
                _shown(zone, record)
                for record in zone.records
                if query.get("name") in {None, record.name}
                and query.get("type") in {None, record.type}
                and query.get("content") in {None, record.content}
            ]
        )

    def _create(self, zone_id: str, sent: Mapping[str, object]) -> None:
        """Create the record described by ``sent`` and return it."""
        error: tuple[HTTPStatus, int, str] | None = None
        shown: dict[str, object] | None = None
        with self._lock:
            zone = self._zone(cloudflare.account(self.root), zone_id)
            if zone is None:
                error = (HTTPStatus.NOT_FOUND, 7003, "Could not route the request")
            else:
                try:
                    record = Record.model_validate(
                        {
                            "id": uuid.uuid4().hex,
                            **{
                                key: sent.get(key)
                                for key in ("type", "name", "content")
                            },
                        }
                    )
                except ValidationError:
                    error = (HTTPStatus.BAD_REQUEST, 9005, "Invalid record")
                else:
                    duplicate = any(
                        (r.type, r.name, r.content)
                        == (record.type, record.name, record.content)
                        for r in zone.records
                    )
                    if duplicate:
                        error = (
                            HTTPStatus.BAD_REQUEST,
                            81058,
                            "An identical record already exists.",
                        )
                    else:
                        cloudflare.add(self.root, zone.id, record)
                        shown = _shown(zone, record)
        if error is not None:
            self._error(*error)
        elif shown is not None:
            self._result(shown)

    def _delete(self, zone_id: str, record_id: str) -> None:
        """Delete ``record_id`` from ``zone_id`` and return its ID."""
        deleted = False
        with self._lock:
            zone = self._zone(cloudflare.account(self.root), zone_id)
            if zone is not None and any(r.id == record_id for r in zone.records):
                cloudflare.remove(self.root, zone.id, record_id)
                deleted = True
        if not deleted:
            self._error(HTTPStatus.NOT_FOUND, 81044, "Record does not exist.")
            return
        self._result({"id": record_id})

    def _record(
        self, zone_id: str, record_id: str, change: Mapping[str, object] | None
    ) -> None:
        """Return ``record_id``, applying ``change`` if provided."""
        shown: dict[str, object] | None = None
        with self._lock:
            zone = self._zone(cloudflare.account(self.root), zone_id)
            found = next(
                (r for r in zone.records if r.id == record_id) if zone else iter(()),
                None,
            )
            if zone is not None and found is not None:
                value = (change or {}).get("content")
                if isinstance(value, str):
                    cloudflare.set_content(self.root, found.name, found.type, value)
                    found = found.model_copy(update={"content": value})
                shown = _shown(zone, found)
        if shown is None:
            self._error(HTTPStatus.NOT_FOUND, 81044, "Record does not exist.")
            return
        self._result(shown)

    def do_GET(self) -> None:
        """Handle a GET lookup."""
        self._serve()

    def do_PATCH(self) -> None:
        """Handle a PATCH record update."""
        self._serve()

    def do_POST(self) -> None:
        """Handle a POST record creation."""
        self._serve()

    def do_DELETE(self) -> None:
        """Handle a DELETE record removal."""
        self._serve()


def serve(root: Path, address: str, certificate: Path, key: Path) -> None:
    """Serve the Cloudflare account under ``root`` on ``address``."""
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()  # guards: requests.jsonl appends and account.json updates
    handler = functools.partial(_Handler, root=root, lock=lock)
    serve_https((address, PORT), handler, certificate, key)


def main() -> None:
    """Command line: serve the account of a directory."""
    parser = argparse.ArgumentParser(
        prog="cloudflare", description=__doc__.splitlines()[0]
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("--address", required=True)
    parser.add_argument("--certificate", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    serve(args.root, args.address, args.certificate, args.key)


if __name__ == "__main__":
    main()
