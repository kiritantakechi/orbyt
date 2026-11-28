"""A stand-in for Cloudflare's API on the emulated internet.

It answers what ddns-scripts' Cloudflare provider and acme.sh's
``dns_cf`` ask, over HTTPS with the test CA's certificate, under
``/client/v4`` as Cloudflare does: a zone by its name
(``/zones?name=``, none for a name that is no zone), a zone's records
by name, type and content
(``/zones/<zone>/dns_records?name=&type=&content=``), one record
(``/zones/<zone>/dns_records/<record>``), a ``PATCH`` of that record's
``content``, a record's creation (``POST`` to the zone's records) and
its removal (``DELETE``), for the account of
``orbyt_tests.sandbox.cloudflare``. A request without the account's
token gets Cloudflare's authentication error. It runs as a daemon of the
sandbox's inet namespace (``python -m``).
"""

import argparse
import functools
import json
import ssl
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, override
from urllib.parse import parse_qs, urlsplit

from pydantic import ValidationError

from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.cloudflare import Record, Request, Zone

if TYPE_CHECKING:
    import socket
    import socketserver

PORT = 443
BASE = ("client", "v4")
BEARER = "Bearer "
# How often a held request looks whether it may answer.
HELD_STEP = 0.05
# Each request is a thread of its own: two that come at once log one
# after the other, and one record changes at a time.
_WRITING = threading.Lock()


def _shown(zone: Zone, record: Record) -> dict[str, object]:
    """Return ``record`` as the API shows it."""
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
    """Return whether ``path`` is under the API's base, and the rest."""
    parts = path.strip("/").split("/")
    return tuple(parts[: len(BASE)]) == BASE, parts[len(BASE) :]


class _Handler(BaseHTTPRequestHandler):
    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: socketserver.BaseServer,
        *,
        root: Path,
    ) -> None:
        """Answer ``request`` for the account under ``root``."""
        self.root = root
        super().__init__(request, client_address, server)

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output free of access logs."""

    def _answer(self, status: HTTPStatus, document: dict[str, object]) -> None:
        # Cloudflare's JSON has no blanks, and the provider's patterns
        # for "success" and "content" are written for it.
        body = json.dumps(document, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _result(self, result: object) -> None:
        document = {"success": True, "errors": [], "messages": [], "result": result}
        if isinstance(result, list):
            # A list comes with its count, which dns_cf reads.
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
        if not isinstance(sent, dict):
            return None
        return {str(name): value for name, value in sent.items()}

    def _logged(self) -> Request:
        """Log the request, wait out a hold, and return it."""
        authorization = self.headers.get("Authorization") or ""
        request = Request(
            method=self.command,
            path=self.path,
            token=authorization.removeprefix(BEARER)
            if authorization.startswith(BEARER)
            else "",
            body=self._body(),
        )
        with _WRITING, (self.root / cloudflare.REQUESTS).open("a") as log:
            log.write(request.model_dump_json() + "\n")
        while (self.root / cloudflare.HOLD).exists():
            time.sleep(HELD_STEP)
        return request

    def _zones(self) -> tuple[Zone, ...]:
        return cloudflare.account(self.root).zones

    def _serve(self) -> None:
        request = self._logged()
        # No account yet, or another's token: no one the API knows.
        known = (self.root / cloudflare.ACCOUNT).is_file()
        if not known or request.token != cloudflare.account(self.root).token:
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
                        for zone in self._zones()
                        if query.get("name") in {None, zone.name}
                    ]
                )
            case ["GET", "zones", zone_id, "dns_records"]:
                self._records(zone_id, query)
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

    def _zone(self, zone_id: str) -> Zone | None:
        return next((zone for zone in self._zones() if zone.id == zone_id), None)

    def _records(self, zone_id: str, query: dict[str, str]) -> None:
        zone = self._zone(zone_id)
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

    def _create(self, zone_id: str, sent: dict[str, object]) -> None:
        """Add the record ``sent`` describes, and answer with it."""
        with _WRITING:
            zone = self._zone(zone_id)
            if zone is None:
                self._error(HTTPStatus.NOT_FOUND, 7003, "Could not route the request")
                return
            try:
                record = Record.model_validate(
                    {
                        "id": uuid.uuid4().hex,
                        **{key: sent.get(key) for key in ("type", "name", "content")},
                    }
                )
            except ValidationError:
                self._error(HTTPStatus.BAD_REQUEST, 9005, "Invalid record")
                return
            if any(
                (r.type, r.name, r.content)
                == (record.type, record.name, record.content)
                for r in zone.records
            ):
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    81058,
                    "An identical record already exists.",
                )
                return
            cloudflare.add(self.root, zone.id, record)
        self._result(_shown(zone, record))

    def _delete(self, zone_id: str, record_id: str) -> None:
        """Take the record away, and answer with its id."""
        with _WRITING:
            zone = self._zone(zone_id)
            if zone is None or all(r.id != record_id for r in zone.records):
                self._error(HTTPStatus.NOT_FOUND, 81044, "Record does not exist.")
                return
            cloudflare.remove(self.root, zone.id, record_id)
        self._result({"id": record_id})

    def _record(
        self, zone_id: str, record_id: str, change: dict[str, object] | None
    ) -> None:
        """Answer with the record, changed first by ``change``."""
        with _WRITING:
            zone = self._zone(zone_id)
            found = next(
                (r for r in zone.records if r.id == record_id) if zone else iter(()),
                None,
            )
            if zone is None or found is None:
                self._error(HTTPStatus.NOT_FOUND, 81044, "Record does not exist.")
                return
            value = (change or {}).get("content")
            if isinstance(value, str):
                cloudflare.set_content(self.root, found.name, found.type, value)
                found = found.model_copy(update={"content": value})
        self._result(_shown(zone, found))

    def do_GET(self) -> None:
        """Answer a lookup."""
        self._serve()

    def do_PATCH(self) -> None:
        """Answer a record's change."""
        self._serve()

    def do_POST(self) -> None:
        """Answer a record's creation."""
        self._serve()

    def do_DELETE(self) -> None:
        """Answer a record's removal."""
        self._serve()


def serve(root: Path, address: str, certificate: Path, key: Path) -> None:
    """Serve the account under ``root`` on ``address``."""
    root.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(_Handler, root=root)
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certificate, key)
    with ThreadingHTTPServer((address, PORT), handler) as server:
        # The handshake runs in each request's thread, as the Releases
        # stand-in's does (releases_api.serve).
        server.socket = context.wrap_socket(
            server.socket, server_side=True, do_handshake_on_connect=False
        )
        server.serve_forever()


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
