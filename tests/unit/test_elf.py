"""Unit tests of orbyt_tests.model.elf.

They read ELF files made here: one loaded segment that holds the
dynamic entries, the string table and the RELA table.
"""

from orbyt_tests.model.elf import (
    DT_NEEDED,
    DT_RELA,
    DT_RELASZ,
    DT_RELR,
    DT_STRTAB,
    DYNAMIC_ENTRY,
    ELF_HEADER,
    PROGRAM_HEADER,
    PT_DYNAMIC,
    PT_LOAD,
    R_AARCH64_RELATIVE,
    RELA_ENTRY,
    Relocations,
    needed,
    relocations,
)

# The segment is loaded at an address other than its file offset, as a
# shared library's second segment is.
BASE = 0x10000
R_AARCH64_GLOB_DAT = 1025


def _elf(
    libraries: tuple[str, ...] = (),
    rela: tuple[int, ...] = (),
    *,
    relr: bool = False,
) -> bytes:
    """Return an ELF file that needs ``libraries``.

    Its RELA table holds relocations of the types ``rela`` names, and
    it has a RELR table when ``relr`` is set.
    """
    headers = ELF_HEADER.size + 2 * PROGRAM_HEADER.size
    strings = b"\0" + b"".join(name.encode() + b"\0" for name in libraries)
    table = b"".join(RELA_ENTRY.pack(0, kind, 0) for kind in rela)
    names, position = [], 1
    for name in libraries:
        names.append(position)
        position += len(name) + 1
    entries = [(DT_NEEDED, name) for name in names]
    count = len(entries) + 3 + (2 if rela else 0) + (1 if relr else 0)
    dynamic_start = headers
    strings_start = dynamic_start + count * DYNAMIC_ENTRY.size
    rela_start = strings_start + len(strings)
    entries.append((DT_STRTAB, BASE + strings_start))
    if rela:
        entries += [(DT_RELA, BASE + rela_start), (DT_RELASZ, len(table))]
    if relr:
        entries.append((DT_RELR, BASE))
    entries += [(0, 0), (0, 0)]
    dynamic = b"".join(DYNAMIC_ENTRY.pack(tag, value) for tag, value in entries)
    end = rela_start + len(table)
    header = ELF_HEADER.pack(b"\x7fELF", 2, ELF_HEADER.size, 2)
    segments = PROGRAM_HEADER.pack(PT_LOAD, 0, BASE, end) + PROGRAM_HEADER.pack(
        PT_DYNAMIC, dynamic_start, BASE + dynamic_start, len(dynamic)
    )
    return header + segments + dynamic + strings + table


def test_the_libraries_a_program_needs() -> None:
    assert needed(_elf(("libubox.so.20261103", "libc.so"))) == [
        "libubox.so.20261103",
        "libc.so",
    ]
    assert needed(_elf()) == []


def test_relative_relocations_counted_in_the_rela_table() -> None:
    kinds = (R_AARCH64_RELATIVE, R_AARCH64_GLOB_DAT, R_AARCH64_RELATIVE)
    assert relocations(_elf(rela=kinds)) == Relocations(relative=2, packed=False)


def test_a_relr_table_packs_them() -> None:
    elf = _elf(rela=(R_AARCH64_GLOB_DAT,), relr=True)
    assert relocations(elf) == Relocations(relative=0, packed=True)


def test_a_file_without_relocations_has_none() -> None:
    assert relocations(_elf(("libc.so",))) == Relocations(relative=0, packed=False)
