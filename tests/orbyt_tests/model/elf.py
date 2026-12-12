"""An arm64 ELF file's dynamic section, as far as the tests read it.

That is the libraries a program needs, for the test app's image
(r4s-services D10), and how it keeps the relocations the dynamic loader
applies (package-tuning D3). It reads the program headers alone: a
stripped file may have no section headers.
"""

import struct
from dataclasses import dataclass

# 64-bit little-endian ELF: the header up to e_phnum, program headers,
# dynamic entries and RELA entries.
ELF_HEADER = struct.Struct("<4sB27xQ16xH")
PROGRAM_HEADER = struct.Struct("<I4xQQ8xQ16x")
DYNAMIC_ENTRY = struct.Struct("<qQ")
RELA_ENTRY = struct.Struct("<QQq")
PT_LOAD, PT_DYNAMIC = 1, 2
DT_NULL, DT_NEEDED, DT_STRTAB, DT_RELA, DT_RELASZ, DT_RELR = 0, 1, 5, 7, 8, 36
R_AARCH64_RELATIVE = 1027
# The type of a relocation is the low half of its r_info.
RELOCATION_TYPE = 0xFFFFFFFF


@dataclass(frozen=True, slots=True)
class Relocations:
    """How an ELF file keeps the relocations the dynamic loader applies.

    ``relative`` counts the relative relocations of its RELA table, and
    ``packed`` says whether it has a RELR table, which holds them
    packed: a linker leaves in RELA only those it cannot pack.
    """

    relative: int
    packed: bool


@dataclass(frozen=True, slots=True)
class _Dynamic:
    """An ELF file's loaded segments and dynamic entries."""

    elf: bytes
    segments: tuple[tuple[int, int, int, int], ...]
    entries: tuple[tuple[int, int], ...]

    def value(self, tag: int) -> int | None:
        """Return the value of the first entry with ``tag``, if any."""
        return next((value for kind, value in self.entries if kind == tag), None)

    def offset(self, address: int) -> int:
        """Return the file offset of a virtual ``address``."""
        for kind, file_offset, virtual, size in self.segments:
            if kind == PT_LOAD and virtual <= address < virtual + size:
                return file_offset + address - virtual
        msg = f"address {address:#x} is in no loaded segment"
        raise ValueError(msg)


def _dynamic(elf: bytes) -> _Dynamic:
    """Read an arm64 ELF file's segments and dynamic entries.

    A static file has no dynamic entries.
    """
    magic, elf_class, program_headers, count = ELF_HEADER.unpack_from(elf)
    if (magic, elf_class) != (b"\x7fELF", 2):
        msg = "not a 64-bit ELF file"
        raise ValueError(msg)
    segments = tuple(
        PROGRAM_HEADER.unpack_from(elf, program_headers + index * PROGRAM_HEADER.size)
        for index in range(count)
    )
    entries: list[tuple[int, int]] = []
    for kind, start, _, size in segments:
        if kind != PT_DYNAMIC:
            continue
        for position in range(start, start + size, DYNAMIC_ENTRY.size):
            tag, value = DYNAMIC_ENTRY.unpack_from(elf, position)
            if tag == DT_NULL:
                break
            entries.append((tag, value))
        break
    return _Dynamic(elf, segments, tuple(entries))


def needed(elf: bytes) -> list[str]:
    """Return the libraries an arm64 ELF file needs (DT_NEEDED)."""
    dynamic = _dynamic(elf)
    table = dynamic.value(DT_STRTAB)
    if table is None:
        return []  # static
    strings = dynamic.offset(table)
    return [
        elf[strings + value : elf.index(b"\0", strings + value)].decode()
        for tag, value in dynamic.entries
        if tag == DT_NEEDED
    ]


def relocations(elf: bytes) -> Relocations:
    """Return how an arm64 ELF file keeps its dynamic relocations."""
    dynamic = _dynamic(elf)
    table, size = dynamic.value(DT_RELA), dynamic.value(DT_RELASZ)
    relative = 0
    if table is not None and size is not None:
        start = dynamic.offset(table)
        relative = sum(
            RELA_ENTRY.unpack_from(elf, position)[1] & RELOCATION_TYPE
            == R_AARCH64_RELATIVE
            for position in range(start, start + size, RELA_ENTRY.size)
        )
    return Relocations(relative, dynamic.value(DT_RELR) is not None)
