"""OCI container image built from the shipped firmware's binaries.

The test application container serves HTTP via ``uhttpd`` and issues
requests via BusyBox ``nc`` and ``uclient-fetch``. Its rootfs is packed
directly from slot A of the factory disk image, producing an ``arm64``
OCI layout without external downloads: BusyBox with its applet symlinks,
``uhttpd``, ``uclient-fetch``, and their required shared libraries,
pushed to the emulated internet registry via ``skopeo``.
"""

import gzip
import hashlib
import io
import json
import tarfile
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from orbyt_tests.model import erofs, process
from orbyt_tests.model.elf import needed
from orbyt_tests.model.image import SECTOR, SLOT_PARTITIONS, read_mbr

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.sandbox.layout import Layout
    from orbyt_tests.sandbox.net import Netns

IMAGE = "orbyt/app"
TAG = "1"
APPLETS = ("sh", "cat", "echo", "ls", "mkdir", "nc", "nslookup", "sleep", "true")
PROGRAMS = ("bin/busybox", "usr/sbin/uhttpd", "bin/uclient-fetch")
LIBRARY_DIRECTORIES = ("lib", "usr/lib")
# musl's dynamic loader doubles as libc.so.
LOADER = ("lib/ld-musl-aarch64.so.1", "libc.so")
# Marker file distinguishing a uniquely stamped image layer.
STAMP = "stamp"
MEDIA = "application/vnd.oci.image"


def extract_root(disk: Path, output: Path) -> Path:
    """Extract slot A's root filesystem from ``disk`` into ``output``.

    Reads the exact EROFS image byte count from the superblock and skips
    the trailing overlay region of the partition.
    """
    image = output.with_suffix(".erofs")
    try:
        with disk.open("rb") as raw, image.open("wb") as copy:
            number = SLOT_PARTITIONS["a"][1]
            root = read_mbr(raw.read(SECTOR)).partition(number)
            raw.seek(root.start + erofs.SUPERBLOCK)
            try:
                remaining = erofs.size(raw.read(erofs.FIELDS.size))
            except ValueError as error:
                error.add_note(f"partition {number} of {disk}")
                raise
            raw.seek(root.start)
            while remaining:
                chunk = raw.read(min(remaining, 1 << 20))
                copy.write(chunk)
                remaining -= len(chunk)
        process.run("fsck.erofs", f"--extract={output}", image)
    finally:
        image.unlink(missing_ok=True)
    return output


def _files(root: Path) -> dict[str, bytes]:
    """Return the programs and all the libraries they need, by path."""
    files: dict[str, bytes] = {}
    pending = list(PROGRAMS)
    while pending:
        name = pending.pop()
        if name in files:
            continue
        files[name] = (
            root / name
        ).read_bytes()  # a library's link, as the file it names
        for library in needed(files[name]):
            found = [
                f"{d}/{library}"
                for d in LIBRARY_DIRECTORIES
                if (root / d / library).exists()
            ]
            if not found:
                msg = f"{library}, which {name} needs, is not in {root}"
                raise FileNotFoundError(msg)
            pending.append(found[0])
    return files


def _layer(root: Path, stamp: str | None) -> bytes:
    """Return the layer as an uncompressed, reproducible tar.

    A ``stamp`` file makes a layer of its own.
    """
    files = _files(root)
    links = {LOADER[0]: LOADER[1], **{f"bin/{applet}": "busybox" for applet in APPLETS}}
    directories = sorted(
        {"www"}
        | {
            str(parent)
            for name in [*files, *links]
            for parent in PurePosixPath(name).parents
        }
        - {"."}
    )
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for directory in directories:
            info = tarfile.TarInfo(directory)
            info.type, info.mode = tarfile.DIRTYPE, 0o755
            tar.addfile(info)
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.mode, info.size = 0o755, len(data)
            tar.addfile(info, io.BytesIO(data))
        for name, target in sorted(links.items()):
            info = tarfile.TarInfo(name)
            info.type, info.linkname = tarfile.SYMTYPE, target
            tar.addfile(info)
        if stamp is not None:
            info = tarfile.TarInfo(STAMP)
            info.mode, info.size = 0o644, len(stamp)
            tar.addfile(info, io.BytesIO(stamp.encode()))
    return buffer.getvalue()


def _blob(layout: Path, data: bytes, media_type: str) -> dict[str, object]:
    digest = hashlib.sha256(data).hexdigest()
    (layout / "blobs" / "sha256" / digest).write_bytes(data)
    return {"mediaType": media_type, "digest": f"sha256:{digest}", "size": len(data)}


def _json(value: object) -> bytes:
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def image_layout(
    root: Path, layout: Path, tag: str = TAG, stamp: str | None = None
) -> Path:
    """Write an OCI layout of ``root``'s programs into ``layout``.

    An image with a ``stamp`` shares no layer with any other.
    """
    (layout / "blobs" / "sha256").mkdir(parents=True)
    tar = _layer(root, stamp)
    layer = _blob(layout, gzip.compress(tar, mtime=0), f"{MEDIA}.layer.v1.tar+gzip")
    config = _blob(
        layout,
        _json(
            {
                "architecture": "arm64",
                "os": "linux",
                "config": {"Cmd": ["/bin/sh"]},
                "rootfs": {
                    "type": "layers",
                    "diff_ids": [f"sha256:{hashlib.sha256(tar).hexdigest()}"],
                },
            }
        ),
        f"{MEDIA}.config.v1+json",
    )
    manifest = _blob(
        layout,
        _json(
            {
                "schemaVersion": 2,
                "mediaType": f"{MEDIA}.manifest.v1+json",
                "config": config,
                "layers": [layer],
            }
        ),
        f"{MEDIA}.manifest.v1+json",
    )
    manifest["annotations"] = {"org.opencontainers.image.ref.name": tag}
    (layout / "index.json").write_bytes(
        _json({"schemaVersion": 2, "manifests": [manifest]})
    )
    (layout / "oci-layout").write_bytes(_json({"imageLayoutVersion": "1.0.0"}))
    return layout


def push(netns: Netns, layout: Path, tag: str, reference: str, sandbox: Layout) -> None:
    """Copy ``layout``'s image ``tag`` to the registry as ``reference``.

    The copy runs in ``netns``, with ``sandbox``'s test CA and signature
    policy.
    """
    netns.run(
        *("skopeo", f"--policy={sandbox.inet / 'policy.json'}", "copy", "--quiet"),
        f"--dest-cert-dir={sandbox.pki.trust}",
        *(f"oci:{layout}:{tag}", f"docker://{reference}"),
        timeout=300,
    )
