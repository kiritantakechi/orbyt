"""Unit tests of the emulated internet's stand-in for Cloudflare.

Its store (orbyt_tests.sandbox.cloudflare), its API (cloudflare_api)
and its DNS (cloudflare_dns), and with them the ACME certificate
authority that validates against that DNS (Pebble).
"""

import itertools
import json
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.cloudflare import Account, Record, Zone
from orbyt_tests.sandbox.cloudflare_dns import answer
from orbyt_tests.sandbox.internet import (
    ACME,
    ACME_DIRECTORY,
    ACME_MANAGEMENT_PORT,
    CLOUDFLARE,
    CLOUDFLARE_NS,
    CLOUDFLARE_ZONE,
)
from orbyt_tests.sandbox.isp import RESOLVER

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from orbyt_tests.sandbox.net import Network

API = f"https://{CLOUDFLARE[0]}/client/v4"
TOKEN = "unit-test-token"
CHALLENGE = "_acme-challenge.host.example.com"
REFUSED, NAME_ERROR = 5, 3
ZONE = Zone(
    id="zone1",
    name=CLOUDFLARE_ZONE,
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
        encoding="utf-8",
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
            encoding="utf-8",
        )
        try:
            until(
                lambda: cloudflare.requests(account),
                timeout=30,
                every=0.1,
                what="held request in the log",
            )
            assert asking.poll() is None
        except BaseException:
            asking.kill()
            raise
    answer, _ = asking.communicate(timeout=30)
    assert json.loads(answer)["success"] is True


def _resolved(
    network: Network, name: str, kind: str, server: str, *, tcp: bool = True
) -> dict[str, object]:
    """Ask ``server`` from the emulated internet, as Pebble does.

    Pebble asks over TCP; ``tcp=False`` asks over UDP.
    """
    over = ("--tcp",) if tcp else ()
    return network["inet"].probe(
        "resolve", name, "--server", server, "--type", kind, *over
    )


def test_dns_cf_s_calls_are_answered_as_cloudflare_s(
    network: Network, account: Path
) -> None:
    # The zone, looked for by each suffix of the challenge's name: only
    # the zone's own name finds it, in the form dns_cf's patterns read.
    for name in (CHALLENGE, "host.example.com"):
        assert json.loads(_curl(network, f"/zones?name={name}").stdout)["result"] == []
    zone = _curl(network, f"/zones?name={CLOUDFLARE_ZONE}").stdout
    assert f'"name":"{CLOUDFLARE_ZONE}"' in zone
    assert '[{"id":"zone1"' in zone
    # No TXT record yet, counted as dns_cf reads it.
    records = "/zones/zone1/dns_records"
    assert '"count":0' in _curl(network, f"{records}?type=TXT&name={CHALLENGE}").stdout
    record = json.dumps(
        {"type": "TXT", "name": CHALLENGE, "content": "tok", "ttl": 120}
    )
    created = _curl(network, records, *("--request", "POST", "--data", record))
    assert json.loads(created.stdout)["result"]["content"] == "tok"
    again = _curl(network, records, *("--request", "POST", "--data", record))
    assert json.loads(again.stdout)["errors"][0]["code"] == 81058
    # What the API wrote is what DNS shows, through the ISP's resolver.
    assert _resolved(network, CHALLENGE, "TXT", RESOLVER[0]) == {
        "rcode": 0,
        "answers": ["tok"],
    }
    # Found by name and content, and removed by its id.
    found = json.loads(
        _curl(network, f"{records}?type=TXT&name={CHALLENGE}&content=tok").stdout
    )
    assert found["result_info"]["count"] == 1
    other = _curl(network, f"{records}?type=TXT&name={CHALLENGE}&content=other")
    assert json.loads(other.stdout)["result"] == []
    identifier = found["result"][0]["id"]
    gone = _curl(network, f"{records}/{identifier}", "--request", "DELETE")
    assert json.loads(gone.stdout)["result"] == {"id": identifier}
    assert cloudflare.records(cloudflare.account(account), CHALLENGE, "TXT") == ()
    assert _resolved(network, CHALLENGE, "TXT", RESOLVER[0]) == {
        "rcode": NAME_ERROR,
        "answers": [],
    }
    assert [request.method for request in cloudflare.requests(account)][-1] == "DELETE"


def test_the_zone_s_records_resolve(network: Network, account: Path) -> None:
    del account  # requested for its records
    for kind, address in (("A", "192.0.2.1"), ("AAAA", "2001:db8::1")):
        for server, tcp in itertools.product(
            (CLOUDFLARE_NS, RESOLVER[0]), (True, False)
        ):
            assert _resolved(network, "host.example.com", kind, server, tcp=tcp) == {
                "rcode": 0,
                "answers": [address],
            }
    # A name of the zone without a record of the type, a name the zone
    # does not hold, and a name under no zone of the account.
    assert _resolved(network, "host.example.com", "TXT", CLOUDFLARE_NS) == {
        "rcode": 0,
        "answers": [],
    }
    missing = _resolved(network, "missing.example.com", "A", CLOUDFLARE_NS)
    assert missing["rcode"] == NAME_ERROR
    assert _resolved(network, "example.org", "A", CLOUDFLARE_NS)["rcode"] == REFUSED


def test_a_long_txt_record_is_sent_in_strings() -> None:
    text = "x" * 300
    state = Account(
        token=TOKEN,
        zones=(
            Zone(
                id="zone1",
                name="example.com",
                records=(
                    Record(id="t", type="TXT", name="t.example.com", content=text),
                ),
            ),
        ),
    )
    query = (
        (7).to_bytes(2)
        + b"\x01\x00"
        + (1).to_bytes(2)
        + bytes(6)
        + b"\x01T\x07example\x03com\x00"
        + (16).to_bytes(2)
        + (1).to_bytes(2)
    )
    reply = answer(state, query)
    # The query's identifier and question come back, one answer after.
    assert reply[:2] == query[:2]
    assert reply[12 : len(query)] == query[12:]
    data = reply[len(query) + 12 :]
    assert data == bytes([255]) + b"x" * 255 + bytes([45]) + b"x" * 45


def test_the_certificate_authority_answers(network: Network) -> None:
    inet, ca = network["inet"], str(network.layout.pki.ca)
    directory = json.loads(inet.run("curl", "--silent", "--cacert", ca, ACME_DIRECTORY))
    assert directory["newOrder"].startswith(f"https://{ACME[0]}/")
    root = inet.run(
        "curl",
        "--silent",
        *("--cacert", ca),
        f"https://{ACME[0]}:{ACME_MANAGEMENT_PORT}/roots/0",
    )
    assert root.startswith("-----BEGIN CERTIFICATE-----")
