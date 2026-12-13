"""A stand-in for oras, the OCI registry client, its registry files.

It answers the oras calls of scripts/toolchain-pull.sh,
toolchain-held.sh and toolchain-push.sh (toolchain-registry D1, D2) for
a registry kept in a directory: each artifact is a directory named by
its reference, holding its one file under the file's name.
A push records its arguments in oras.args beside the registry.
``orbyt_tests.model.github`` installs it as oras, which runs it with
the registry's directory, then oras's arguments.
"""

import shutil
import sys
from pathlib import Path


def _option(args: list[str], name: str) -> str | None:
    return args[args.index(name) + 1] if name in args else None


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
            output = Path(_option(args, "--output") or ".")
            for file in found.iterdir():
                shutil.copy(file, output / file.name)
        case ["manifest", "fetch"]:
            if not artifact(registry, reference).is_dir():
                sys.exit(f"Error: {reference}: not found")
        case ["login", *_]:
            sys.stdin.read()
        case ["push", *_]:
            reference, layer = args[-2:]
            name = layer.split(":", 1)[0]
            stored = artifact(registry, reference)
            stored.mkdir(parents=True, exist_ok=True)
            shutil.copy(Path(name), stored / name)
            text = "".join(f"{arg}\n" for arg in args)
            registry.with_name("oras.args").write_text(text, encoding="utf-8")
        case _:
            sys.exit(f"unexpected oras {args}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
