"""The account the stand-in for Cloudflare serves.

One account under ``<root>``: the API token it accepts and its zones
with their records, in ``account.json``. The API (``cloudflare_api``)
changes a record's content, adds a record and takes one away when asked
to, appends every request it gets to ``requests.jsonl`` before it
answers, and answers none while ``hold`` exists: a test then sees a
request under way. The DNS (``cloudflare_dns``) answers from the same
records. The tests write the account and read the rest.
"""

import contextlib
import json
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from orbyt_tests.model.data import read_json, write_json

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable
    from pathlib import Path

ACCOUNT = "account.json"
REQUESTS = "requests.jsonl"
HOLD = "hold"

type RecordType = Literal["A", "AAAA", "TXT"]


class Record(BaseModel):
    """A record of a zone."""

    model_config = ConfigDict(frozen=True)

    id: str
    type: RecordType
    name: str
    content: str
    proxied: bool = False


class Zone(BaseModel):
    """A zone of the account, with its records."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    records: tuple[Record, ...] = ()


class Account(BaseModel):
    """The account: the token that may use it, and its zones."""

    model_config = ConfigDict(frozen=True)

    token: str
    zones: tuple[Zone, ...] = ()


class Request(BaseModel):
    """A request the API got, as it logs it.

    ``token`` is the bearer token it carried, empty if none, and
    ``body`` what it sent, parsed.
    """

    model_config = ConfigDict(frozen=True)

    method: str
    path: str
    token: str
    body: dict[str, object] | None = None


def account(root: Path) -> Account:
    """Return the account under ``root``."""
    return read_json(root / ACCOUNT, Account)


def write(root: Path, state: Account) -> None:
    """Make ``state`` the account under ``root``."""
    root.mkdir(parents=True, exist_ok=True)
    write_json(root / ACCOUNT, state)


def set_token(root: Path, token: str) -> None:
    """Have the account accept ``token`` alone from now on."""
    write(root, account(root).model_copy(update={"token": token}))


def records(state: Account, name: str, kind: RecordType) -> tuple[Record, ...]:
    """Return the account's records ``name`` of type ``kind``."""
    return tuple(
        record
        for zone in state.zones
        for record in zone.records
        if (record.name, record.type) == (name, kind)
    )


def find(state: Account, name: str, kind: RecordType) -> Record:
    """Return the account's one record ``name`` of type ``kind``."""
    found = records(state, name, kind)
    if len(found) != 1:
        msg = f"the account has {len(found)} {kind} records {name}"
        raise LookupError(msg)
    return found[0]


def content(root: Path, name: str, kind: RecordType) -> str:
    """Return what the record ``name`` of type ``kind`` holds."""
    return find(account(root), name, kind).content


def _rewrite(
    root: Path, zone_id: str | None, change: Callable[[Record], Iterable[Record]]
) -> None:
    """Replace each record by ``change``'s, in one zone or in all."""
    state = account(root)
    zones = tuple(
        zone.model_copy(
            update={
                "records": tuple(
                    changed for record in zone.records for changed in change(record)
                )
            }
        )
        if zone_id in {None, zone.id}
        else zone
        for zone in state.zones
    )
    write(root, state.model_copy(update={"zones": zones}))


def set_content(root: Path, name: str, kind: RecordType, value: str) -> None:
    """Have the record ``name`` of type ``kind`` hold ``value``."""
    target = find(account(root), name, kind)
    _rewrite(
        root,
        None,
        lambda record: (
            [record.model_copy(update={"content": value})]
            if record == target
            else [record]
        ),
    )


def add(root: Path, zone_id: str, record: Record) -> None:
    """Add ``record`` to the zone ``zone_id``."""
    state = account(root)
    zones = tuple(
        zone.model_copy(update={"records": (*zone.records, record)})
        if zone.id == zone_id
        else zone
        for zone in state.zones
    )
    write(root, state.model_copy(update={"zones": zones}))


def remove(root: Path, zone_id: str, record_id: str) -> None:
    """Take the record ``record_id`` out of the zone ``zone_id``."""
    _rewrite(root, zone_id, lambda record: [] if record.id == record_id else [record])


def requests(root: Path) -> list[Request]:
    """Return the requests the API got, oldest first."""
    log = root / REQUESTS
    if not log.is_file():
        return []
    return [
        Request.model_validate(json.loads(line))
        for line in log.read_text(encoding="utf-8").splitlines()
    ]


def forget(root: Path) -> None:
    """Empty the log of the requests."""
    (root / REQUESTS).unlink(missing_ok=True)


@contextlib.contextmanager
def held(root: Path) -> Generator[None]:
    """Keep the API from answering meanwhile.

    A request it gets is logged at once and answered when this ends.
    """
    hold = root / HOLD
    hold.touch()
    try:
        yield
    finally:
        hold.unlink(missing_ok=True)
