"""Unit tests of orbyt_tests.sandbox.cloudflare and cloudflare_api.

They are the emulated internet's Cloudflare API stand-in and its store.
"""

import json
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.cloudflare import Account, Record, Zone
from orbyt_tests.sandbox.internet import CLOUDFLARE

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.sandbox.net import Network

API = f"https://{CLOUDFLARE[0]}/client/v4"
TOKEN = "unit-test-token"
ZONE = Zone(
    id="zone1",
    name="example.com",
    records=(
        Record(id="record4", type="A", name="host.example.com", content="192.0.2.1"),
        Record(
            id="record6", type="AAAA", name="host.example.com", content="2001:db8::1"
        ),
    ),
)


def _curl(
    network: Network, path: str, *options: str, token: str = TOKEN
) -> subprocess.CompletedProcess[str]:
    """Ask the API as the provider does, a bearer token in a header."""
    return subprocess.run(
        network["inet"].argv(
            "curl",
            "--silent",
            *("--cacert", str(network.layout.pki.ca)),
            *("--header", f"Authorization: Bearer {token}"),
            *("--header", "Content-Type: application/json"),
            *options,
            f"{API}{path}",
        ),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def account(network: Network) -> Iterator[Path]:
    """Give the stand-in an account of one zone; empty its log after."""
    root = network.layout.cloudflare
    cloudflare.write(root, Account(token=TOKEN, zones=(ZONE,)))
    cloudflare.forget(root)
    yield root
    cloudflare.forget(root)


def test_the_provider_s_calls_are_answered_as_cloudflare_s(
    network: Network, account: Path
) -> None:
    # The zone by its name, the record by name and type, the record by
    # its id, and its change: the provider's four calls.
    zones = _curl(network, "/zones?name=example.com")
    # Without blanks, as the provider's patterns expect it.
    assert '"success":true' in zones.stdout
    assert [zone["id"] for zone in json.loads(zones.stdout)["result"]] == ["zone1"]
    other = _curl(network, "/zones?name=other.example")
    assert json.loads(other.stdout)["result"] == []
    records = "/zones/zone1/dns_records"
    listed = json.loads(
        _curl(network, f"{records}?name=host.example.com&type=AAAA").stdout
    )
    assert [record["id"] for record in listed["result"]] == ["record6"]
    one = _curl(network, "/zones/zone1/dns_records/record4")
    assert '"content":"192.0.2.1"' in one.stdout
    changed = _curl(
        network,
        "/zones/zone1/dns_records/record4",
        *("--request", "PATCH", "--data", '{"content":"192.0.2.2"}'),
    )
    assert json.loads(changed.stdout)["result"]["content"] == "192.0.2.2"
    assert cloudflare.content(account, "host.example.com", "A") == "192.0.2.2"
    # The other record is as it was.
    assert cloudflare.content(account, "host.example.com", "AAAA") == "2001:db8::1"
    assert [(request.method, request.body) for request in cloudflare.requests(account)][
        -1
    ] == ("PATCH", {"content": "192.0.2.2"})


def test_another_token_is_refused(network: Network, account: Path) -> None:
    refused = _curl(network, "/zones?name=example.com", token="another-token")
    answer = json.loads(refused.stdout)
    assert answer["success"] is False
    assert answer["errors"][0]["code"] == 9109
    assert [request.token for request in cloudflare.requests(account)] == [
        "another-token"
    ]
    # The account's new token is the one accepted from then on.
    cloudflare.set_token(account, "another-token")
    assert json.loads(
        _curl(network, "/zones?name=example.com", token="another-token").stdout
    )["success"]
    assert not json.loads(_curl(network, "/zones?name=example.com").stdout)["success"]


def test_a_held_request_is_logged_and_answered_after(
    network: Network, account: Path
) -> None:
    with cloudflare.held(account):
        asking = subprocess.Popen(
            network["inet"].argv(
                "curl",
                "--silent",
                *("--cacert", str(network.layout.pki.ca)),
                *("--header", f"Authorization: Bearer {TOKEN}"),
                f"{API}/zones?name=example.com",
            ),
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            until(
                lambda: cloudflare.requests(account),
                timeout=30,
                every=0.1,
                what="the held request in the log",
            )
            assert asking.poll() is None
        except BaseException:
            asking.kill()
            raise
    answer, _ = asking.communicate(timeout=30)
    assert json.loads(answer)["success"] is True
