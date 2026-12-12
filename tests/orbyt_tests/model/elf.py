"""An arm64 ELF file's dynamic section, as far as the tests read it.

That is the libraries a program needs, for the test app's image
(r4s-services D10), and how it keeps the relocations the dynamic loader
applies (package-tuning D3). It reads the program headers alone: a
stripped file may have no section headers.
"""

import struct
from dataclasses import dataclass

# A 64-bit ELF file's first bytes: its magic and its class.
IDENT = b"\x7fELF\x02"
# 64-bit little-endian ELF: the header up to e_phnum, a program
# header, a dynamic entry and a RELA entry.
ELF_HEADER = struct.Struct("<5s27xQ16xH")
PROGRAM_HEADER = struct.Struct("<I4xQQ8xQ16x")
DYNAMIC_ENTRY = struct.Struct("<qQ")
RELA_ENTRY = struct.Struct("<QQq")
PT_LOAD, PT_DYNAMIC = 1, 2
DT_NULL, DT_NEEDED, DT_STRTAB, DT_RELA, DT_RELASZ, DT_RELR = 0, 1, 5, 7, 8, 36
R_AARCH64_RELATIVE = 1027
# ELF64_R_TYPE: a relocation's type is the low half of its r_info.
R_TYPE_MASK = 0xFFFFFFFF


@dataclass(frozen=True, slots=True)
class Relocations:
    """How an ELF file keeps the relocations the dynamic loader applies.

    ``relative`` counts the relative relocations of its RELA table, and
    ``packed`` says whether it has a RELR table, which holds them
    packed: a linker leaves in RELA only those it cannot pack.
    """

    relative: int
    packed: bool

    @property
    def unpacked(self) -> bool:
        """Whether it has relative relocations and no RELR table."""
        return self.relative > 0 and not self.packed


@dataclass(frozen=True, slots=True)
class _Segment:
    """A program header: its segment's type and its place."""

    kind: int
    offset: int
    address: int
    size: int

    @property
    def end(self) -> int:
        """The address after the segment's last byte in the file."""
        return self.address + self.size


@dataclass(frozen=True, slots=True)
class _Dynamic:
    """An ELF file's segments and dynamic entries."""

    segments: tuple[_Segment, ...]
    entries: tuple[tuple[int, int], ...]

    def value(self, tag: int) -> int | None:
        """Return the value of the first entry with ``tag``, if any."""
        return next((value for kind, value in self.entries if kind == tag), None)

    def offset(self, address: int) -> int:
        """Return the file offset of a virtual ``address``."""
        for segment in self.segments:
            if segment.kind == PT_LOAD and segment.address <= address < segment.end:
                return segment.offset + address - segment.address
        msg = f"address {address:#x} is in no loaded segment"
        raise ValueError(msg)


def _dynamic(elf: bytes) -> _Dynamic:
    """Read an arm64 ELF file's segments and dynamic entries.

    A static file has no dynamic entries.
    """
    ident, headers, count = ELF_HEADER.unpack_from(elf)
    if ident != IDENT:
        msg = "not a 64-bit ELF file"
        raise ValueError(msg)
    segments = tuple(
        _Segment(
            *PROGRAM_HEADER.unpack_from(elf, headers + index * PROGRAM_HEADER.size)
        )
        for index in range(count)
    )
    entries: list[tuple[int, int]] = []
    dynamic = next(
        (segment for segment in segments if segment.kind == PT_DYNAMIC), None
    )
    if dynamic is not None:
        for position in range(
            dynamic.offset, dynamic.offset + dynamic.size, DYNAMIC_ENTRY.size
        ):
            tag, value = DYNAMIC_ENTRY.unpack_from(elf, position)
            if tag == DT_NULL:
                break
            entries.append((tag, value))
    return _Dynamic(segments, tuple(entries))


def needed(elf: bytes) -> list[str]:
    """Return the libraries an arm64 ELF file needs (DT_NEEDED)."""
    dynamic = _dynamic(elf)
    string_table = dynamic.value(DT_STRTAB)
    if string_table is None:
        return []  # static
    strings = dynamic.offset(string_table)
    return [
        elf[strings + name : elf.index(b"\0", strings + name)].decode()
        for tag, name in dynamic.entries
        if tag == DT_NEEDED
    ]


def relocations(elf: bytes) -> Relocations:
    """Return how an arm64 ELF file keeps its dynamic relocations."""
    dynamic = _dynamic(elf)
    rela_table, rela_size = dynamic.value(DT_RELA), dynamic.value(DT_RELASZ)
    relative = 0
    if rela_table is not None and rela_size is not None:
        start = dynamic.offset(rela_table)
        relative = sum(
            RELA_ENTRY.unpack_from(elf, position)[1] & R_TYPE_MASK == R_AARCH64_RELATIVE
            for position in range(start, start + rela_size, RELA_ENTRY.size)
        )
    return Relocations(relative, packed=dynamic.value(DT_RELR) is not None)
