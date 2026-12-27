"""Directory-backed stand-in for the ``oras`` OCI registry client.

Answers the ``oras`` calls of ``scripts/toolchain-pull.sh``,
``toolchain-held.sh`` and ``toolchain-push.sh`` against a local
directory: each artifact is a subdirectory named by its reference,
holding its layer under the file's basename. Push arguments are recorded
in ``oras.args`` beside the registry. ``orbyt_tests.model.github``
installs it as ``oras``.
"""

import shutil
import sys
from pathlib import Path

from orbyt_tests.model.command_line import option


def artifact(registry: Path, reference: str) -> Path:
    """Return where ``registry`` keeps the artifact ``reference``."""
    return registry / reference.replace("/", "%")


def main(registry: Path, args: list[str]) -> None:
    """Answer oras ``args`` for the registry in ``registry``."""
    reference = args[-1]
    match args[:2]:
        case ["pull", *_]:
            found = artifact(registry, reference)
            if not found.is_dir():
                sys.exit(f"Error: {reference}: not found")
            output = Path(option(args, "--output") or ".")
            for file in found.iterdir():
                shutil.copy(file, output / file.name)
        case ["manifest", "fetch"]:
            if not artifact(registry, reference).is_dir():
                sys.exit(f"Error: {reference}: not found")
        case ["login", *_]:
            sys.stdin.read()
        case ["push", *_]:
            reference, layer = args[-2:]
            source = Path(layer.split(":", 1)[0])
            stored = artifact(registry, reference)
            stored.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, stored / source.name)
            text = "".join(f"{arg}\n" for arg in args)
            registry.with_name("oras.args").write_text(text, encoding="utf-8")
        case _:
            sys.exit(f"unexpected oras {args}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
