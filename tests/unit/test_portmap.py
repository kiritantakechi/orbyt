"""Unit tests of the port-mapping clients' messages.

What each client sends and what it reads of an answer, against bytes
written out from the protocols' documents (RFC 6886, RFC 6887, UPnP
IGD); the exchanges themselves run against the router
(orbyt_tests.sandbox.portmap).
"""

import ipaddress
import socket
import struct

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

WAN = "192.0.2.81"
HOST = "10.0.0.20"
HOST6 = "2001:db8:100::20"
NONCE = bytes(range(PCP_NONCE))
SERVICE = "urn:schemas-upnp-org:service:WANIPConnection:1"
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
    call = soap_request(
        SERVICE, "AddPortMapping", {"NewExternalPort": 4001, "NewRemoteHost": "<&>"}
    ).decode()
    assert f'<u:AddPortMapping xmlns:u="{SERVICE}">' in call
    assert "<NewExternalPort>4001</NewExternalPort>" in call
    assert "<NewRemoteHost>&lt;&amp;&gt;</NewRemoteHost>" in call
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
