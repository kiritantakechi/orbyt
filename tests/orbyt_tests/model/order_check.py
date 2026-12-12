"""order-check: a module's helpers come before their callers.

Every module of the harness and the tests, and every script and library
module of the shell, reads top-down (docs/conventions.md, "Order and
naming in a module"): a function is defined before the first function
that calls it, so that a reader meets nothing undefined. ``order-check``
(``just check order``) fails on every function defined below a function
that calls it, and names the file and both functions.

A Python function or class calls a module-level function or class by
its name, outside annotations and unless a name of its own, a parameter
or a variable, takes it; a shell function calls one by its name as a
word outside comments.
"""

import argparse
import ast
import re
import sys
from pathlib import Path

from orbyt_tests.model.lib_check import COMMENT, FUNCTION
from orbyt_tests.model.repository import REPO_DIR

# The line that closes a shell function, as shfmt writes it.
FUNCTION_END = re.compile(r"^[)}]$", re.MULTILINE)
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _annotations(node: ast.AST) -> set[int]:
    """Return the ids of the nodes inside ``node``'s annotations."""
    roots: list[ast.AST] = []
    for child in ast.walk(node):
        if isinstance(child, ast.arg) and child.annotation is not None:
            roots.append(child.annotation)
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            roots += [child.returns] if child.returns is not None else []
        elif isinstance(child, ast.AnnAssign):
            roots.append(child.annotation)
    return {id(inner) for root in roots for inner in ast.walk(root)}


def _python_calls(node: ast.AST) -> set[str]:
    """Return the names ``node`` reads that are not its own."""
    skipped = _annotations(node)
    own = {child.arg for child in ast.walk(node) if isinstance(child, ast.arg)}
    own |= {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store)
    }
    read = {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name)
        and isinstance(child.ctx, ast.Load)
        and id(child) not in skipped
    }
    return read - own


def python_order(path: Path) -> list[tuple[str, str]]:
    """Return each (caller, function) of ``path`` out of order."""
    body = ast.parse(path.read_text(encoding="utf-8")).body
    definitions = [node for node in body if isinstance(node, DEFINITIONS)]
    place = {node.name: index for index, node in enumerate(definitions)}
    return [
        (node.name, name)
        for index, node in enumerate(definitions)
        for name in sorted(_python_calls(node) & place.keys(), key=place.__getitem__)
        if place[name] > index
    ]


def _shell_bodies(text: str) -> list[tuple[str, str]]:
    """Return the shell functions of ``text`` with their code."""
    bodies = []
    for match in FUNCTION.finditer(text):
        end = FUNCTION_END.search(text, match.end())
        body = text[match.end() : end.start() if end else len(text)]
        bodies.append((str(match[1]), COMMENT.sub(r"\1", body)))
    return bodies


def shell_order(path: Path) -> list[tuple[str, str]]:
    """Return each (caller, function) of ``path`` out of order."""
    bodies = _shell_bodies(path.read_text(encoding="utf-8"))
    return [
        (name, later)
        for index, (name, body) in enumerate(bodies)
        for later, _ in bodies[index + 1 :]
        if re.search(rf"\b{later}\b", body)
    ]


def misordered(repo: Path) -> list[str]:
    """Return a problem for each function below one that calls it."""
    python = [
        path
        for path in sorted((repo / "tests").rglob("*.py"))
        if not any(part.startswith(".venv") for part in path.parts)
    ]
    shell = sorted((repo / "scripts").glob("*.sh"))
    shell += sorted((repo / "scripts" / "lib").glob("*.sh"))
    found = [(path, python_order(path)) for path in python]
    found += [(path, shell_order(path)) for path in shell]
    return [
        f"{path.relative_to(repo)}: {function} comes after {caller}, which calls it"
        for path, problems in found
        for caller, function in problems
    ]


def main(argv: list[str] | None = None) -> int:
    """Check every module's order of functions; print the problems."""
    parser = argparse.ArgumentParser(
        prog="order-check", description=__doc__.splitlines()[0]
    )
    parser.add_argument("--repo", type=Path, default=REPO_DIR, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    problems = misordered(args.repo)
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
