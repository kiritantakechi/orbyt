"""Unit tests of orbyt_tests.model.elf.

They read ELF files made here: one loaded segment that holds the string
table, the RELA table and, last, the dynamic entries; or, for symbols,
one that holds the code, then the symbol tables and section headers.
"""

from orbyt_tests.model.elf import (
    DF_TEXTREL,
    DT_FLAGS,
    DT_NEEDED,
    DT_NULL,
    DT_RELA,
    DT_RELASZ,
    DT_RELR,
    DT_STRTAB,
    DT_TEXTREL,
    DYNAMIC_ENTRY,
    ELF_HEADER,
    EM_AARCH64,
    ET_EXEC,
    FILE_TYPE,
    IDENT,
    IDENT_SIZE,
    PROGRAM_HEADER,
    PT_DYNAMIC,
    PT_LOAD,
    R_AARCH64_RELATIVE,
    RELA_ENTRY,
    SECTION_HEADER,
    SHT_DYNSYM,
    SHT_SYMTAB,
    STT_FUNC,
    SYMBOL,
    Relocations,
    function,
    has_text_relocations,
    is_position_dependent,
    needed,
    relocations,
)

# The segment is loaded at an address other than its file offset, as a
# shared library's second segment is.
BASE = 0x10000
R_AARCH64_GLOB_DAT = 1025
ET_REL, ET_DYN = 1, 3
EM_X86_64 = 62


def _elf(
    libraries: tuple[str, ...] = (),
    rela: tuple[int, ...] = (),
    *,
    relr: bool = False,
    more: tuple[tuple[int, int], ...] = (),
) -> bytes:
    """Return an ELF file that needs ``libraries``.

    Its RELA table holds relocations of the types ``rela`` names, it
    has a RELR table when ``relr`` is set, and the dynamic entries
    ``more`` (tag, value) last.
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
    entries += more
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


# The code's offset in the file and its size; a function is at an
# offset of the code.
CODE, CODE_SIZE = 0x100, 0x100
STT_OBJECT = 1
# The header's size, as a real one's, after its section header fields
# e_shoff and e_shnum.
HEADER_SIZE = 64
SECTION_FIELDS = (40, 60)


def _section(kind: int, offset: int, size: int, *, link: int = 0) -> bytes:
    """Return a section header of ``kind``.

    Its section is the bytes at ``offset``.
    """
    raw = bytearray(SECTION_HEADER.size)
    raw[4:8] = kind.to_bytes(4, "little")
    raw[24:32] = offset.to_bytes(8, "little")
    raw[32:40] = size.to_bytes(8, "little")
    raw[40:44] = link.to_bytes(4, "little")
    return bytes(raw)


def _symbols(*tables: tuple[int, tuple[tuple[str, int, int, int], ...]]) -> bytes:
    """Return an ELF file with symbol ``tables``, each of its type.

    A symbol is its name, type, offset in the code and size; the code
    is loaded at BASE.
    """
    elf = bytearray(CODE + CODE_SIZE)
    elf[: ELF_HEADER.size] = ELF_HEADER.pack(IDENT, HEADER_SIZE, 1)
    elf[HEADER_SIZE : HEADER_SIZE + PROGRAM_HEADER.size] = PROGRAM_HEADER.pack(
        PT_LOAD, CODE, BASE, CODE_SIZE
    )
    sections = [bytes(SECTION_HEADER.size)]
    for kind, symbols in tables:
        strings = b"\0"
        entries = bytes(SYMBOL.size)
        for name, symbol_type, offset, size in symbols:
            entries += SYMBOL.pack(len(strings), symbol_type, BASE + offset, size)
            strings += name.encode() + b"\0"
        sections.append(_section(kind, len(elf), len(entries), link=len(sections) + 1))
        elf += entries
        sections.append(_section(3, len(elf), len(strings)))
        elf += strings
    table = len(elf)
    elf += b"".join(sections)
    shoff, shnum = SECTION_FIELDS
    elf[shoff : shoff + 8] = table.to_bytes(8, "little")
    elf[shnum : shnum + 2] = len(sections).to_bytes(2, "little")
    return bytes(elf)


def test_a_place_in_a_function_is_named_by_it() -> None:
    elf = _symbols(
        (
            SHT_SYMTAB,
            (("table", STT_OBJECT, 0x00, 0x20), ("main", STT_FUNC, 0x20, 0x40)),
        )
    )
    assert function(elf, CODE + 0x34) == "main+0x14"
    assert function(elf, CODE + 0x20) == "main+0x0"


def test_a_place_in_no_function_is_named_by_none() -> None:
    elf = _symbols((SHT_SYMTAB, (("main", STT_FUNC, 0x20, 0x40),)))
    # Past the function, in an object, and outside the loaded code.
    assert function(elf, CODE + 0x60) is None
    assert (
        function(_symbols((SHT_SYMTAB, (("table", STT_OBJECT, 0, 0x20),))), CODE)
        is None
    )
    assert function(elf, 0x10) is None


def test_the_full_symbol_table_names_a_local_function() -> None:
    # The dynamic one has only the exported functions.
    elf = _symbols(
        (SHT_DYNSYM, (("exported", STT_FUNC, 0x00, 0x80),)),
        (
            SHT_SYMTAB,
            (("exported", STT_FUNC, 0x00, 0x10), ("local", STT_FUNC, 0x10, 0x70)),
        ),
    )
    assert function(elf, CODE + 0x18) == "local+0x8"


def test_the_dynamic_symbols_name_an_exported_function() -> None:
    elf = _symbols((SHT_DYNSYM, (("exported", STT_FUNC, 0x00, 0x80),)))
    assert function(elf, CODE + 0x18) == "exported+0x18"


def test_a_file_without_section_headers_names_nothing() -> None:
    # As a stripped one may be.
    assert function(_elf(("libc.so",)), 0x40) is None


def _typed(kind: int, machine: int = EM_AARCH64) -> bytes:
    """Return an ELF file of the type ``kind`` for ``machine``."""
    elf = bytearray(_elf())
    FILE_TYPE.pack_into(elf, IDENT_SIZE, kind, machine)
    return bytes(elf)


def test_a_program_linked_at_a_fixed_address() -> None:
    assert is_position_dependent(_typed(ET_EXEC))


def test_pie_programs_libraries_and_modules_are_not() -> None:
    assert not is_position_dependent(_typed(ET_DYN))
    assert not is_position_dependent(_typed(ET_REL))


def test_a_file_for_another_machine_is_not_one_of_the_programs() -> None:
    assert not is_position_dependent(_typed(ET_EXEC, EM_X86_64))


def test_code_relocated_by_either_mark() -> None:
    assert has_text_relocations(_elf(more=((DT_TEXTREL, 0),)))
    assert has_text_relocations(_elf(more=((DT_FLAGS, DF_TEXTREL),)))


def test_a_file_that_relocates_only_data_does_not() -> None:
    bind_now = 0x8  # DF_BIND_NOW
    assert not has_text_relocations(_elf(rela=(R_AARCH64_RELATIVE,), relr=True))
    assert not has_text_relocations(_elf(more=((DT_FLAGS, bind_now),)))
