"""Read an EROFS image's byte size from its superblock.

Each slot's root partition begins with its read-only EROFS image,
followed by the writable overlay area.
"""

import struct

# struct erofs_super_block, at byte 1024 of the image: its magic, then
# blkszbits at 12 and blocks at 36.
SUPERBLOCK = 1024
FIELDS = struct.Struct("<I8xB23xI")
MAGIC = 0xE0F5E1E2


def size(superblock: bytes) -> int:
    """Return the size of an image, read from its superblock.

    ``superblock`` holds the image's bytes from SUPERBLOCK on, FIELDS'
    size of them at least.
    """
    magic, block_bits, blocks = FIELDS.unpack_from(superblock)
    if magic != MAGIC:
        msg = f"no EROFS superblock (magic {magic:#x})"
        raise ValueError(msg)
    return int(blocks) << int(block_bits)
