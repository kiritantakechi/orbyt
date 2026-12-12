"""Unit tests of orbyt_tests.model.elf.

They read ELF files made here: one loaded segment that holds the string
table, the RELA table and, last, the dynamic entries.
"""

from orbyt_tests.model.elf import (
    DT_NEEDED,
    DT_NULL,
    DT_RELA,
    DT_RELASZ,
    DT_RELR,
    DT_STRTAB,
    DYNAMIC_ENTRY,
    ELF_HEADER,
    IDENT,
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
    strings, names = b"\0", []
    for library in libraries:
        names.append(len(strings))
        strings += library.encode() + b"\0"
    rela_table = b"".join(RELA_ENTRY.pack(0, kind, 0) for kind in rela)
    strings_start = ELF_HEADER.size + 2 * PROGRAM_HEADER.size
    rela_start = strings_start + len(strings)
    dynamic_start = rela_start + len(rela_table)
    entries = [(DT_NEEDED, name) for name in names]
    entries.append((DT_STRTAB, BASE + strings_start))
    if rela:
        entries += [(DT_RELA, BASE + rela_start), (DT_RELASZ, len(rela_table))]
    if relr:
        entries.append((DT_RELR, BASE))
    entries.append((DT_NULL, 0))
    dynamic = b"".join(DYNAMIC_ENTRY.pack(tag, value) for tag, value in entries)
    end = dynamic_start + len(dynamic)
    header = ELF_HEADER.pack(IDENT, ELF_HEADER.size, 2)
    segments = PROGRAM_HEADER.pack(PT_LOAD, 0, BASE, end) + PROGRAM_HEADER.pack(
        PT_DYNAMIC, dynamic_start, BASE + dynamic_start, len(dynamic)
    )
    return header + segments + strings + rela_table + dynamic


def test_the_libraries_a_program_needs() -> None:
    assert needed(_elf(("libubox.so.20261103", "libc.so"))) == [
        "libubox.so.20261103",
        "libc.so",
    ]
    assert needed(_elf()) == []


def test_relative_relocations_counted_in_the_rela_table() -> None:
    kinds = (R_AARCH64_RELATIVE, R_AARCH64_GLOB_DAT, R_AARCH64_RELATIVE)
    found = relocations(_elf(rela=kinds))
    assert found == Relocations(relative=2, packed=False)
    assert found.unpacked


def test_a_relr_table_packs_them() -> None:
    found = relocations(_elf(rela=(R_AARCH64_GLOB_DAT,), relr=True))
    assert found == Relocations(relative=0, packed=True)
    assert not found.unpacked


def test_a_file_without_relocations_has_none() -> None:
    found = relocations(_elf(("libc.so",)))
    assert found == Relocations(relative=0, packed=False)
    assert not found.unpacked
