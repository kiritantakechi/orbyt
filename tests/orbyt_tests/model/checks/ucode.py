"""ucode: compile device ucode with the pinned OpenWrt ucode compiler.

Covers feed programs and modules, rpcd plugins, theme templates and
config-push's device modules, compiled with the ucode version pinned in
``nix/ucode.nix``. Reports syntax errors and imports of names that a
repository module does not export, naming the file and line.

Stand-in modules replace router-native modules (``fs``, ``uci``,
``ubus`` and similar) on the host, exporting the names device code
imports from them.
"""

import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR, repository_files

INTERPRETERS = frozenset({"#!/usr/bin/ucode", "#!/usr/bin/env ucode"})
# Where the image keeps ucode modules: an import of 'orbyt.ab' finds
# usr/share/ucode/orbyt/ab.uc. The feed's packages keep their modules
# and rpcd plugins at the paths they install them to, but a LuCI package
# its modules in ucode/, which luci.mk installs below luci/. A push
# brings its own, push.*. The metrics' collectors are no modules but
# programs, which the exporter loads from there.
MODULES = (
    (re.compile(r"^scripts/config-push\.d/(push/.+\.uc)$"), r"\1"),
    (re.compile(r"/files/usr/share/ucode/(?!node-exporter/)(.+\.uc)$"), r"\1"),
    (re.compile(r"^feed/luci/[^/]+/ucode/(.+\.uc)$"), r"luci/\1"),
)
RPCD_PLUGINS = "usr/share/rpcd/ucode/"
DEVICE_CODE = ("feed/", "files/", "scripts/config-push.d/")
IMPORT = re.compile(r"^\s*import\s+(.+?)\s+from\s+'([^']+)'", re.MULTILINE | re.DOTALL)
NAMED = re.compile(r"\{(.*?)\}", re.DOTALL)


@dataclass(frozen=True, slots=True)
class Source:
    """A ucode source of the device and how ucode compiles it.

    ``flags`` are the compiler's: ``-cmodule`` for a module, which
    exports, ``-T`` for a template, ``-c`` alone for a program.
    """

    path: Path
    flags: tuple[str, ...]


def _is_ucode(name: str) -> bool:
    """Return whether the repository file ``name`` is ucode."""
    if name.endswith((".uc", ".ut")) or RPCD_PLUGINS in name:
        return True
    if not name.startswith(DEVICE_CODE):
        return False
    with (REPO_DIR / name).open("rb") as file:
        first = file.readline().decode("utf-8", errors="replace").rstrip("\n")
    return first in INTERPRETERS


def module_path(name: str) -> str | None:
    """Return where the image keeps the module ``name`` of ours.

    That is its path below /usr/share/ucode; None for a file that is no
    module.
    """
    for pattern, path in MODULES:
        if (found := pattern.search(name)) is not None:
            return found.expand(path)
    return None


def _flags(name: str) -> tuple[str, ...]:
    """Return the compiler's flags for the ucode file ``name``."""
    if name.endswith(".ut"):
        return ("-c", "-T")
    return ("-c",) if module_path(name) is None else ("-cmodule",)


def sources() -> list[Source]:
    """Return the device's ucode sources."""
    return [
        Source(REPO_DIR / name, _flags(name))
        for name in repository_files()
        if _is_ucode(name)
    ]


def imports(text: str) -> list[tuple[str, list[str]]]:
    """Return each module ``text`` imports with the names it takes.

    A default import takes ``default``; a namespace import takes none.
    """
    found: list[tuple[str, list[str]]] = []
    for match in IMPORT.finditer(text):
        clause, module = str(match[1]), str(match[2])
        named = NAMED.search(clause)
        names = []
        if named:
            items = (item.split(" as ")[0].strip() for item in named[1].split(","))
            names = [item for item in items if item]
        head = NAMED.sub("", clause).strip().rstrip(",").strip()
        if head and not head.startswith("*"):
            names.append("default")
        found.append((module, names))
    return found


def _export(name: str) -> str:
    """Return a stand-in's export of ``name``."""
    if name == "default":
        return "export default null;"
    return f"export const {name} = null;"


def write_modules(found: list[Source], directory: Path) -> None:
    """Put the modules that the sources import into ``directory``.

    The repository's own are linked where the image keeps them; the
    others are native, and a stand-in takes the place of each.
    """
    exported: dict[str, set[str]] = {}
    for source in found:
        path = module_path(source.path.relative_to(REPO_DIR).as_posix())
        if path is not None:
            module = directory / path
            module.parent.mkdir(parents=True, exist_ok=True)
            module.symlink_to(source.path)
        for name, names in imports(source.path.read_text(encoding="utf-8")):
            if not name.startswith("."):
                exported.setdefault(name, set()).update(names)
    for name, names in exported.items():
        module = directory / (name.replace(".", "/") + ".uc")
        if module.exists():
            continue
        module.parent.mkdir(parents=True, exist_ok=True)
        lines = ["'use strict';", *(_export(name) for name in sorted(names))]
        module.write_text("\n".join(lines) + "\n", encoding="utf-8")


def problems() -> list[str]:
    """Return the compiler's report on each source that fails."""
    found = sources()
    errors = []
    with tempfile.TemporaryDirectory(prefix="orbyt-ucode-") as modules:
        write_modules(found, Path(modules))
        for source in found:
            result = process.result(
                "ucode",
                *source.flags,
                *("-o", "/dev/null"),
                *("-L", f"{modules}/*.uc"),
                source.path,
            )
            if result.returncode != 0:
                report = (result.stderr or result.stdout).strip()
                name = source.path.relative_to(REPO_DIR)
                errors.append(f"{name}:\n{report}")
    return errors
