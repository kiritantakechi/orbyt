"""Unit tests of the port-mapping clients' messages.

What each client sends and what it reads of an answer, against bytes
written out from the protocols' documents (RFC 6886, RFC 6887, UPnP
IGD); the exchanges themselves run against the router
(orbyt_tests.sandbox.portmap).
"""

import argparse
import ipaddress
import json
import re
import shutil
import socket
import struct
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.sandbox import portmap
from orbyt_tests.sandbox.portmap import (
    GATEWAY,
    PCP_NONCE,
    Mapping,
    igd_control,
    natpmp_answer,
    natpmp_request,
    pcp_answer,
    pcp_request,
    soap_answer,
    soap_request,
    ssdp_location,
    ssdp_search,
)

if TYPE_CHECKING:
    from pathlib import Path

WAN = "192.0.2.81"
HOST = "10.0.0.20"
HOST6 = "2001:db8:100::20"
NONCE = bytes(range(PCP_NONCE))
SERVICE = "urn:schemas-upnp-org:service:WANIPConnection:1"
UPNP_PATCH = (
    REPO_DIR
    / "patches"
    / "luci"
    / "0011-luci-app-upnp-delete-a-mapping-by-its-protocol-and-p.patch"
)
# A gateway's description, as far as a control point reads it: the
# device's first service maps nothing.
DESCRIPTION = f"""<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0"><device>
<deviceType>{GATEWAY}</deviceType>
<serviceList><service>
<serviceType>urn:schemas-upnp-org:service:Layer3Forwarding:1</serviceType>
<controlURL>/ctl/L3F</controlURL></service></serviceList>
<deviceList><device><deviceList><device><serviceList><service>
<serviceType>{SERVICE}</serviceType>
<serviceId>urn:upnp-org:serviceId:WANIPConn1</serviceId>
<SCPDURL>/WANIPCn.xml</SCPDURL>
<controlURL>/ctl/IPConn</controlURL>
<eventSubURL>/evt/IPConn</eventSubURL>
</service></serviceList></device></deviceList></device></deviceList>
</device></root>"""


def test_natpmp_asks_for_the_address_and_for_a_mapping() -> None:
    assert natpmp_request(None) == bytes(2)
    # Version 0, opcode 1 for UDP, the ports and the lifetime.
    assert natpmp_request(Mapping("udp", 4000, 4001, 60)) == struct.pack(
        "!BBHHHI", 0, 1, 0, 4000, 4001, 60
    )
    assert natpmp_request(Mapping("tcp", 4000))[1] == len(b"12")


def test_natpmp_answers_are_read() -> None:
    address = struct.pack("!BBHI", 0, 128, 0, 77) + socket.inet_aton(WAN)
    assert natpmp_answer(address) == {"answered": True, "result": 0, "address": WAN}
    mapped = struct.pack("!BBHIHHI", 0, 129, 0, 77, 4000, 4001, 60)
    assert natpmp_answer(mapped) == {
        "answered": True,
        "result": 0,
        "internal": 4000,
        "external": 4001,
        "lifetime": 60,
    }
    # A refusal has its result and nothing mapped: 2 is "not
    # authorized".
    refused = struct.pack("!BBHIHHI", 0, 130, 2, 77, 4000, 0, 0)
    assert natpmp_answer(refused)["result"] == len(b"12")


def test_pcp_asks_with_the_client_s_address() -> None:
    request = pcp_request(HOST, Mapping("tcp", 4000, 4001, 60), NONCE)
    assert len(request) == 24 + 36
    version, opcode, _, lifetime, client = struct.unpack_from("!BBHI16s", request)
    assert (version, opcode, lifetime) == (2, 1, 60)
    # An IPv4 address is written mapped into IPv6.
    assert ipaddress.IPv6Address(client).ipv4_mapped == ipaddress.IPv4Address(HOST)
    nonce, protocol, _, internal, external, wanted = struct.unpack_from(
        "!12sB3sHH16s", request, 24
    )
    assert (nonce, protocol, internal, external) == (
        NONCE,
        socket.IPPROTO_TCP,
        4000,
        4001,
    )
    assert wanted == bytes(16)
    # An IPv6 client is written as it is.
    six = pcp_request(HOST6, Mapping("udp", 4000), NONCE)
    assert ipaddress.IPv6Address(six[8:24]) == ipaddress.IPv6Address(HOST6)


def test_pcp_answers_are_read() -> None:
    head = struct.pack("!BBBBII12s", 2, 0x81, 0, 0, 60, 77, bytes(12))
    mapped = struct.pack(
        "!12sB3sHH16s",
        NONCE,
        socket.IPPROTO_TCP,
        bytes(3),
        4000,
        4001,
        ipaddress.IPv6Address(f"::ffff:{WAN}").packed,
    )
    assert pcp_answer(head + mapped) == {
        "answered": True,
        "result": 0,
        "lifetime": 60,
        "nonce": NONCE.hex(),
        "internal": 4000,
        "external": 4001,
        "address": WAN,
    }
    # A refusal: 2 is "not authorized"; and an address of IPv6.
    refused = struct.pack("!BBBBII12s", 2, 0x81, 0, 2, 0, 77, bytes(12))
    assert pcp_answer(refused + mapped)["result"] == len(b"12")
    six = mapped[:20] + ipaddress.IPv6Address(HOST6).packed
    assert pcp_answer(head + six)["address"] == HOST6


def test_a_search_s_answer_gives_the_description() -> None:
    assert GATEWAY.encode() in ssdp_search()
    assert b'MAN: "ssdp:discover"' in ssdp_search()
    answer = (
        b"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=120\r\n"
        b"ST: " + GATEWAY.encode() + b"\r\n"
        b"Location: http://10.0.0.1:5000/rootDesc.xml\r\nEXT:\r\n\r\n"
    )
    assert ssdp_location(answer) == "http://10.0.0.1:5000/rootDesc.xml"
    assert ssdp_location(b"HTTP/1.1 200 OK\r\nEXT:\r\n\r\n") is None


def test_a_description_s_mapping_service_is_found() -> None:
    assert igd_control(DESCRIPTION) == (SERVICE, "/ctl/IPConn")
    assert igd_control("<root><device/></root>") is None


def test_soap_calls_and_answers() -> None:
    payload = "<img src=x onerror=1>"
    args = portmap._igd_arguments(
        argparse.Namespace(
            external=40008,
            protocol="tcp",
            internal=8007,
            client=HOST,
            description=payload,
            lifetime=3600,
        )
    )
    assert args["NewPortMappingDescription"] == payload
    call = soap_request(SERVICE, "AddPortMapping", args).decode()
    assert f'<u:AddPortMapping xmlns:u="{SERVICE}">' in call
    assert "<NewExternalPort>40008</NewExternalPort>" in call
    assert (
        "<NewPortMappingDescription>&lt;img src=x onerror=1&gt;"
        "</NewPortMappingDescription>"
    ) in call
    given = (
        "<s:Body><u:GetExternalIPAddressResponse>"
        f"<NewExternalIPAddress>{WAN}</NewExternalIPAddress>"
        "</u:GetExternalIPAddressResponse></s:Body>"
    )
    assert soap_answer(200, given) == {
        "answered": True,
        "status": 200,
        "NewExternalIPAddress": WAN,
    }
    refused = (
        "<s:Fault><detail><UPnPError><errorCode>718</errorCode>"
        "<errorDescription>ConflictInMappingEntry</errorDescription>"
        "</UPnPError></detail></s:Fault>"
    )
    assert soap_answer(500, refused) == {"answered": True, "status": 500, "error": 718}


def test_luci_upnp_patch_parses_nft_lines_and_deletes_by_protocol_and_port(
    tmp_path: Path,
) -> None:
    patch = UPNP_PATCH.read_text(encoding="utf-8")
    # Every view rendering rule.descr preserves '%h' HTML escaping.
    assert patch.count("'%h'.format(rule.descr)") == 3
    if shutil.which("ucode") is None:
        pytest.skip("host ucode is available on Linux alone")
    (nft_match,) = re.findall(
        r"^\s*(let m = match\(line, /.+/\);\s*)$", patch, re.MULTILINE
    )
    (token_match,) = re.findall(
        r"^\+\s*(const mapping = match\(req\.args\?\.token, /.+/\);\s*)$",
        patch,
        re.MULTILINE,
    )
    (sed_call,) = re.findall(
        r"^\+\s*(system\(\['sed', '-i', '-e',"
        r" `/\^\$\{mapping\[0\]\}:/d`, leasefile\]\);\s*)$",
        patch,
        re.MULTILINE,
    )
    script = tmp_path / "probe.uc"
    script.write_text(
        "'use strict';\n"
        "function parse_line(line) {\n"
        f"\t{nft_match.strip()}\n"
        "\tif (!m) return null;\n"
        "\tlet rule = {\n"
        "\t\tproto: (m[1] == '0x6') ? 'TCP' : 'UDP',\n"
        "\t\textport: +m[2],\n"
        "\t\tintaddr: arrtoip(iptoarr(m[4])),\n"
        "\t\tintport: +m[5],\n"
        "\t};\n"
        "\trule.token = `${rule.proto}:${rule.extport}`;\n"
        "\treturn rule;\n"
        "}\n"
        "function delete_token(leasefile, token) {\n"
        "\tlet req = { args: { token } };\n"
        f"\t{token_match.strip()}\n"
        "\tif (!mapping) return 'Bad request';\n"
        f"\t{sed_call.strip()}\n"
        "\treturn 'OK';\n"
        "}\n"
        "if (ARGV[0] == 'parse')\n"
        "\tprintf('%J\\n', map(json(ARGV[1]), parse_line));\n"
        "else\n"
        "\tprint(delete_token(ARGV[1], ARGV[2]), '\\n');\n",
        encoding="utf-8",
    )
    lines = [
        (
            '\t\tiif "pppoe-wan" @nh,72,8 0x6 th dport 40009'
            " counter packets 5 bytes 300 dnat ip to 10.0.0.20:8007 # handle 11"
        ),
        (
            '\t\tiif "pppoe-wan" @nh,72,8 0x11 th dport 40009'
            " dnat ip to 10.0.0.20:8007 # handle 12"
        ),
    ]
    parsed = json.loads(process.run("ucode", script, "parse", json.dumps(lines)))
    assert parsed == [
        {
            "proto": "TCP",
            "extport": 40009,
            "intaddr": HOST,
            "intport": 8007,
            "token": "TCP:40009",
        },
        {
            "proto": "UDP",
            "extport": 40009,
            "intaddr": HOST,
            "intport": 8007,
            "token": "UDP:40009",
        },
    ]
    leases = tmp_path / "upnp.leases"
    initial = (
        f"TCP:4000:{HOST}:8007:9999999999:prefix port\n"
        f"TCP:40009:{HOST}:8007:9999999999:target tcp\n"
        f"UDP:40009:{HOST}:8007:9999999999:same port udp\n"
        f"TCP:40010:{HOST}:8007:9999999999:other tcp\n"
    )
    leases.write_text(initial, encoding="utf-8")
    for invalid in ("1", "TCP:40009;1d", "", "ICMP:40009", "TCP:40009\n1d"):
        result = process.run("ucode", script, "delete", leases, invalid).strip()
        assert result == "Bad request", invalid
    assert leases.read_text(encoding="utf-8") == initial
    assert process.run("ucode", script, "delete", leases, "TCP:40009").strip() == "OK"
    assert leases.read_text(encoding="utf-8") == (
        f"TCP:4000:{HOST}:8007:9999999999:prefix port\n"
        f"UDP:40009:{HOST}:8007:9999999999:same port udp\n"
        f"TCP:40010:{HOST}:8007:9999999999:other tcp\n"
    )
