"""What the router is, read from what its tools print.

(orbyt_tests.device.state)

netstat's listening sockets with their processes, the processes' tree
from their stat lines, the accounts, uci's options with the values a
first boot generates masked, and the lines that tell two states apart.
"""

from orbyt_tests.device.state import (
    GENERATED_VALUE,
    Socket,
    State,
    descendants,
    differences,
    mask,
    parse_accounts,
    parse_devices,
    parse_parents,
    parse_sockets,
    placed,
)

# busybox's netstat -lntupW, as an image of 2026-12-11 printed it.
NETSTAT = """\
Active Internet connections (only servers)
Proto Recv-Q Send-Q Local Address           Foreign Address         State       \
PID/Program name
tcp        0      0 127.0.0.1:53            0.0.0.0:*               LISTEN      \
2874/dnsmasq
tcp        0      0 0.0.0.0:445             0.0.0.0:*               LISTEN      -
tcp        0      0 fe80::5054:ff:fe12:3456:53 :::*                 LISTEN      \
2874/dnsmasq
tcp        0      0 127.0.0.1:41112         0.0.0.0:*               LISTEN      \
2980/tailscaled
udp        0      0 0.0.0.0:35810           0.0.0.0:*                           \
2874/dnsmasq
udp        0      0 0.0.0.0:41641           0.0.0.0:*                           \
2980/tailscaled
udp        0      0 :::547                  :::*                                \
1954/odhcpd
"""
EPHEMERAL = (32768, 60999)


def test_netstat_s_sockets_are_those_on_fixed_ports() -> None:
    assert parse_sockets(NETSTAT, EPHEMERAL) == (
        Socket("tcp", "127.0.0.1", 53, 2874),
        Socket("tcp", "0.0.0.0", 445, None),  # noqa: S104 # read, not bound
        Socket("tcp", "fe80::5054:ff:fe12:3456", 53, 2874),
        Socket("udp", "::", 547, 1954),
    )


def test_a_socket_reads_as_netstat_names_it() -> None:
    assert str(Socket("udp", "::", 547, 1954)) == "udp :::547"


# ip -o addr show, as the same image printed it.
ADDRESSES = """\
1: lo    inet 127.0.0.1/8 scope host lo\\       valid_lft forever preferred_lft forever
5: br-lan    inet 10.0.0.1/24 brd 10.0.0.255 scope global br-lan\\       \
valid_lft forever
5: br-lan    inet6 fe80::5054:ff:fe12:3456/64 scope link proto kernel_ll \\       \
valid_lft
9: pppoe-wan    inet 100.64.0.2 peer 100.64.0.1/32 scope global pppoe-wan\\       \
valid_lft
"""


def test_each_address_has_its_device() -> None:
    assert parse_devices(ADDRESSES) == {
        "127.0.0.1": "lo",
        "10.0.0.1": "br-lan",
        "fe80::5054:ff:fe12:3456": "br-lan",
        "100.64.0.2": "pppoe-wan",
    }


def test_a_socket_is_placed_by_its_address_s_device() -> None:
    devices = parse_devices(ADDRESSES)
    assert [
        placed(socket, devices) for socket in parse_sockets(NETSTAT, EPHEMERAL)
    ] == ["tcp inet lo:53", "tcp inet *:445", "tcp inet6 br-lan:53", "udp inet6 *:547"]
    assert placed(Socket("tcp", "192.0.2.1", 80, None), devices) == (
        "tcp inet 192.0.2.1:80"
    )


def test_a_process_s_name_may_hold_spaces_and_parentheses() -> None:
    stats = "1 (procd) S 0 1\n42 (my (odd) name) S 1 42\n43 (sh) R 42 43\n"
    assert parse_parents(stats) == {1: 0, 42: 1, 43: 42}


def test_a_process_tree_holds_every_level_below() -> None:
    parents = {1: 0, 10: 1, 11: 10, 12: 11, 20: 1}
    assert descendants(parents, 10) == {10, 11, 12}
    assert descendants(parents, 12) == {12}


def test_accounts_are_names_and_ids() -> None:
    passwd = (
        "root:x:0:0:root:/root:/bin/ash\nnetwork:*:101:101:network:/var:/bin/false\n"
    )
    group = "root:x:0:\nnetwork:!:101:\n"
    assert parse_accounts(passwd, group) == {
        "user root 0:0",
        "user network 101:101",
        "group root 0",
        "group network 101",
    }


def test_a_generated_value_is_masked() -> None:
    options = (
        "network.globals=globals\nnetwork.globals.ula_prefix='fd6b:e3ee:1a3a::/48'\n"
    )
    assert mask(options, frozenset({"network.globals.ula_prefix"})) == {
        "network.globals=globals",
        f"network.globals.ula_prefix={GENERATED_VALUE}",
    }


def _state(**parts: frozenset[str]) -> State:
    """Return a state that holds ``parts`` and nothing else."""
    empty: frozenset[str] = frozenset()
    return State(
        **{
            "options": empty,
            "enabled": empty,
            "instances": empty,
            "running": empty,
            "listening": empty,
            "accounts": empty,
            **parts,
        }
    )


def test_two_states_differ_by_each_line_either_lacks() -> None:
    upgraded = _state(options=frozenset({"network.wg0.fwmark='0x100'", "a.b.c='1'"}))
    fresh = _state(options=frozenset({"a.b.c='1'"}), enabled=frozenset({"S99honk"}))
    assert differences(upgraded, fresh, ("upgraded", "fresh")) == [
        "options, upgraded alone: network.wg0.fwmark='0x100'",
        "enabled, fresh alone: S99honk",
    ]
    assert differences(fresh, fresh, ("upgraded", "fresh")) == []
