"""A proxy provider's subscriptions on the emulated internet.

The stand-in for GitHub's Releases API (``releases_api``) serves each
subscription ``offer`` put in its store at
``https://<its name>/subscriptions/<name>``, as a provider does: the
share links of its nodes, one per line and base64-encoded. It records
the address each fetch came from, which ``fetched_from`` reads. The
tests change the store; the API only reads it.
"""

import base64
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

# The store's directory of subscriptions, beside the repositories' (a
# GitHub owner's name never starts with a dot), and the suffix of the
# record of a subscription's fetches.
SUBSCRIPTIONS = ".subscriptions"
FETCHED_FROM = ".from"


def offer(root: Path, name: str, links: Sequence[str]) -> None:
    """Serve ``links`` as subscription ``name`` and reset its log."""
    directory = root / SUBSCRIPTIONS
    directory.mkdir(parents=True, exist_ok=True)
    body = base64.b64encode("".join(f"{link}\n" for link in links).encode())
    staged = directory / f".{name}.new"
    staged.write_bytes(body)
    staged.replace(directory / name)
    (directory / f"{name}{FETCHED_FROM}").unlink(missing_ok=True)


def withdraw(root: Path, name: str) -> None:
    """Stop serving the subscription ``name``: its URL answers 404."""
    (root / SUBSCRIPTIONS / name).unlink(missing_ok=True)


def fetched_from(root: Path, name: str) -> list[str]:
    """Return the address of each fetch of ``name`` since its offer."""
    record = root / SUBSCRIPTIONS / f"{name}{FETCHED_FROM}"
    return record.read_text(encoding="utf-8").splitlines() if record.is_file() else []
