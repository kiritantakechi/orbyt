"""An arm64 ELF file's dynamic section and symbols, as tests read them.

That is the libraries a program needs, for the test app's image
(r4s-services D10), how it keeps the relocations the dynamic loader
applies (package-tuning D3), whether it was linked at a fixed address
or has its code relocated (hardening-baseline D2), and the function a
place in it belongs to, which names where a ubsan build trapped
(weekly-ubsan D3). All but the last read the file header and the
program headers alone: a stripped file may have no section headers;
the last needs them, and the symbol tables they point to.
"""

import struct
from dataclasses import dataclass

# A 64-bit ELF file's first bytes: its magic and its class.
IDENT = b"\x7fELF\x02"
# 64-bit little-endian ELF: the header up to e_phnum, a program
# header, a dynamic entry and a RELA entry.
ELF_HEADER = struct.Struct("<5s27xQ16xH")
# The file's type and machine, which follow its identification
# (e_ident, 16 bytes).
IDENT_SIZE = 16
FILE_TYPE = struct.Struct("<HH")
ET_EXEC = 2
EM_AARCH64 = 183
PROGRAM_HEADER = struct.Struct("<I4xQQ8xQ16x")
DYNAMIC_ENTRY = struct.Struct("<qQ")
RELA_ENTRY = struct.Struct("<QQq")
# The section headers' place and count, a section header (its type,
# offset, size and linked section) and a symbol (its name, type, value
# and size).
SECTIONS = struct.Struct("<40xQ12xH")
SECTION_HEADER = struct.Struct("<4xI16xQQI20x")
SYMBOL = struct.Struct("<IB3xQQ")
SHT_SYMTAB, SHT_DYNSYM = 2, 11
STT_FUNC = 2
# ELF64_ST_TYPE: a symbol's type is the low half of its st_info.
ST_TYPE_MASK = 0xF
PT_LOAD, PT_DYNAMIC = 1, 2
DT_NULL, DT_NEEDED, DT_STRTAB, DT_RELA, DT_RELASZ, DT_RELR = 0, 1, 5, 7, 8, 36
DT_TEXTREL, DT_FLAGS = 22, 30
# DT_FLAGS's bit that DT_TEXTREL stands for in newer files.
DF_TEXTREL = 0x4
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


@dataclass(frozen=True, slots=True)
class _Section:
    """A section header: its section's type and place, and its link."""

    kind: int
    offset: int
    size: int
    link: int


def _sections(elf: bytes) -> tuple[_Section, ...]:
    """Return the section headers; a stripped file may have none."""
    table, count = SECTIONS.unpack_from(elf)
    return tuple(
        _Section(*SECTION_HEADER.unpack_from(elf, table + index * SECTION_HEADER.size))
        for index in range(count if table else 0)
    )


def _address(dynamic: _Dynamic, offset: int) -> int | None:
    """Return the virtual address of a file ``offset``, if loaded."""
    for segment in dynamic.segments:
        if segment.kind == PT_LOAD and segment.offset <= offset < (
            segment.offset + segment.size
        ):
            return segment.address + offset - segment.offset
    return None


def function(elf: bytes, offset: int) -> str | None:
    """Return the function at a file ``offset``, as name+delta.

    The full symbol table names a local function too; without it the
    dynamic one names only the exported functions. None when neither
    has a function there, or the file has no section headers.
    """
    address = _address(_dynamic(elf), offset)
    sections = _sections(elf)
    tables = sorted(
        (section for section in sections if section.kind in {SHT_SYMTAB, SHT_DYNSYM}),
        key=lambda section: section.kind != SHT_SYMTAB,
    )
    if address is None or not tables:
        return None
    table = tables[0]
    strings = sections[table.link].offset
    for position in range(table.offset, table.offset + table.size, SYMBOL.size):
        name, info, value, size = SYMBOL.unpack_from(elf, position)
        if info & ST_TYPE_MASK == STT_FUNC and value <= address < value + size:
            label = elf[strings + name : elf.index(b"\0", strings + name)].decode()
            return f"{label}+{address - value:#x}"
    return None


def is_position_dependent(elf: bytes) -> bool:
    """Return whether an arm64 ELF file is linked at a fixed address.

    That is a program built without PIE (``ET_EXEC``). A PIE program, a
    shared library and the dynamic loader are ``ET_DYN``, a kernel
    module is ``ET_REL``; a file for another machine is none of the
    image's programs.
    """
    kind, machine = FILE_TYPE.unpack_from(elf, IDENT_SIZE)
    return (machine, kind) == (EM_AARCH64, ET_EXEC)


def has_text_relocations(elf: bytes) -> bool:
    """Return whether an arm64 ELF file has its code relocated.

    That is relocations in a read-only segment, which its linker marks
    with ``DT_TEXTREL`` or with ``DF_TEXTREL`` in ``DT_FLAGS``. musl's
    dynamic loader applies relocations without making a segment
    writable first, so such a file faults as it loads.
    """
    dynamic = _dynamic(elf)
    flags = dynamic.value(DT_FLAGS) or 0
    return dynamic.value(DT_TEXTREL) is not None or bool(flags & DF_TEXTREL)
