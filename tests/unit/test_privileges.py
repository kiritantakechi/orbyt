"""Unit tests of orbyt_tests.model.privileges.

They read a status as Linux 6.18 writes it, the lines the module does
not read included.
"""

from orbyt_tests.model.privileges import CAPABILITIES, Privileges, capabilities

# The status of a process procd jailed as root, with tailscaled's
# capabilities.
JAILED = """\
Name:\ttailscaled
Umask:\t0022
State:\tS (sleeping)
Uid:\t0\t0\t0\t0
Gid:\t0\t0\t0\t0
CapInh:\t0000000000000000
CapPrm:\t0000000000003400
CapEff:\t0000000000003400
CapBnd:\t0000000000003400
CapAmb:\t0000000000000000
NoNewPrivs:\t1
Seccomp:\t0
"""
# Every capability of Linux 6.18, as root's shell holds them.
EVERY = f"{(1 << len(CAPABILITIES)) - 1:016x}"


def test_a_jailed_process_s_privileges() -> None:
    held = Privileges.parse(JAILED)
    assert held.users == (0, 0, 0, 0)
    network = frozenset({"CAP_NET_BIND_SERVICE", "CAP_NET_ADMIN", "CAP_NET_RAW"})
    assert held.effective == held.permitted == held.bounding == network
    assert held.ambient == frozenset()
    assert held.no_new_privs


def test_a_user_s_process_with_ambient_capabilities() -> None:
    # sing-box's: its own user's, the capabilities ujail raised ambient.
    status = JAILED.replace("0\t0\t0\t0", "5566\t5566\t5566\t5566").replace(
        "CapAmb:\t0000000000000000", "CapAmb:\t0000000000003400"
    )
    held = Privileges.parse(status)
    assert held.users == (5566,) * 4
    network = frozenset({"CAP_NET_BIND_SERVICE", "CAP_NET_ADMIN", "CAP_NET_RAW"})
    assert held.ambient == held.effective == network


def test_a_user_s_process_without_capabilities() -> None:
    status = (
        JAILED.replace("0\t0\t0\t0", "32768\t32768\t32768\t32768")
        .replace("0000000000003400", "0000000000000000")
        .replace("NoNewPrivs:\t1", "NoNewPrivs:\t0")
    )
    held = Privileges.parse(status)
    assert held.users == (32768,) * 4
    assert held.effective == held.permitted == held.bounding == frozenset()
    assert not held.no_new_privs


def test_every_capability_by_its_name() -> None:
    assert len(CAPABILITIES) == 41
    assert capabilities(EVERY) == frozenset(CAPABILITIES)
    bpf = {"CAP_SYS_ADMIN", "CAP_PERFMON", "CAP_BPF"}
    assert capabilities("000000c000200000") == bpf


def test_a_newer_kernel_s_capability_by_its_number() -> None:
    assert capabilities(f"{1 << 41:x}") == {"capability 41"}
