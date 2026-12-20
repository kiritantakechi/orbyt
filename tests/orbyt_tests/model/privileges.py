"""What a process may do: its user and its capabilities.

The kernel shows them in ``/proc/<pid>/status``: the real, effective,
saved and file-system user (``Uid``), each capability set as a
hexadecimal mask (``CapEff``, ``CapPrm``, ``CapBnd``, and ``CapAmb``,
what an exec passes on to a program without file capabilities), and
whether an exec can give the process a privilege it lacks
(``NoNewPrivs``) (service-privileges D1).
"""

from dataclasses import dataclass

# Linux's capabilities by number, as of Linux 6.18: bit n of a mask is
# the nth.
CAPABILITIES = (
    "CAP_CHOWN",
    "CAP_DAC_OVERRIDE",
    "CAP_DAC_READ_SEARCH",
    "CAP_FOWNER",
    "CAP_FSETID",
    "CAP_KILL",
    "CAP_SETGID",
    "CAP_SETUID",
    "CAP_SETPCAP",
    "CAP_LINUX_IMMUTABLE",
    "CAP_NET_BIND_SERVICE",
    "CAP_NET_BROADCAST",
    "CAP_NET_ADMIN",
    "CAP_NET_RAW",
    "CAP_IPC_LOCK",
    "CAP_IPC_OWNER",
    "CAP_SYS_MODULE",
    "CAP_SYS_RAWIO",
    "CAP_SYS_CHROOT",
    "CAP_SYS_PTRACE",
    "CAP_SYS_PACCT",
    "CAP_SYS_ADMIN",
    "CAP_SYS_BOOT",
    "CAP_SYS_NICE",
    "CAP_SYS_RESOURCE",
    "CAP_SYS_TIME",
    "CAP_SYS_TTY_CONFIG",
    "CAP_MKNOD",
    "CAP_LEASE",
    "CAP_AUDIT_WRITE",
    "CAP_AUDIT_CONTROL",
    "CAP_SETFCAP",
    "CAP_MAC_OVERRIDE",
    "CAP_MAC_ADMIN",
    "CAP_SYSLOG",
    "CAP_WAKE_ALARM",
    "CAP_BLOCK_SUSPEND",
    "CAP_AUDIT_READ",
    "CAP_PERFMON",
    "CAP_BPF",
    "CAP_CHECKPOINT_RESTORE",
)


def capabilities(mask: str) -> frozenset[str]:
    """Return the capabilities of a hexadecimal ``mask``, by name.

    A bit past the last capability this module names is named by its
    number, so that a newer kernel's shows rather than vanishes.
    """
    bits = int(mask, 16)
    return frozenset(
        CAPABILITIES[bit] if bit < len(CAPABILITIES) else f"capability {bit}"
        for bit in range(bits.bit_length())
        if bits >> bit & 1
    )


@dataclass(frozen=True, slots=True)
class Privileges:
    """A process's user, capabilities and whether it may gain more."""

    # The real, effective, saved and file-system user, in that order.
    users: tuple[int, ...]
    effective: frozenset[str]
    permitted: frozenset[str]
    bounding: frozenset[str]
    ambient: frozenset[str]
    no_new_privs: bool

    @classmethod
    def parse(cls, status: str) -> Privileges:
        """Return the privileges ``/proc/<pid>/status`` shows."""
        fields = dict(line.split(":", 1) for line in status.splitlines() if ":" in line)
        return cls(
            users=tuple(int(user) for user in fields["Uid"].split()),
            effective=capabilities(fields["CapEff"].strip()),
            permitted=capabilities(fields["CapPrm"].strip()),
            bounding=capabilities(fields["CapBnd"].strip()),
            ambient=capabilities(fields["CapAmb"].strip()),
            no_new_privs=fields["NoNewPrivs"].strip() == "1",
        )
