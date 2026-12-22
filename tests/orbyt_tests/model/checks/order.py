"""order: a module's helpers come before their callers.

Every module of the harness and the tests, and every script and library
module of the shell, reads top-down (docs/conventions.md, "Order and
naming in a module"): a function is defined before the first function
that calls it, so that a reader meets nothing undefined. A problem names
the file, the function defined below one that calls it, and that one.

A Python function or class calls a module-level function or class by
its name, outside annotations and unless a name of its own, a parameter
or a variable, takes it; a shell function calls one by its name as a
word outside comments.
"""

import ast
import re

from orbyt_tests.model.checks import shell
from orbyt_tests.model.repository import REPO_DIR, repository_files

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


def python_order(text: str) -> list[tuple[str, str]]:
    """Return each (caller, function) out of order in Python code."""
    body = ast.parse(text).body
    definitions = [node for node in body if isinstance(node, DEFINITIONS)]
    place = {node.name: index for index, node in enumerate(definitions)}
    return [
        (node.name, name)
        for index, node in enumerate(definitions)
        for name in sorted(_python_calls(node) & place.keys(), key=place.__getitem__)
        if place[name] > index
    ]


def shell_order(text: str) -> list[tuple[str, str]]:
    """Return each (caller, function) out of order in shell code."""
    functions = shell.functions(text)
    return [
        (caller.name, function.name)
        for index, caller in enumerate(functions)
        for function in functions[index + 1 :]
        if re.search(rf"\b{function.name}\b", caller.body)
    ]


def problems() -> list[str]:
    """Return each function that comes after one that calls it."""
    python = [REPO_DIR / name for name in repository_files("tests/*.py")]
    scripts = shell.scripts() + shell.library()
    return [
        f"{path.relative_to(REPO_DIR)}: {function} comes after {caller}, which calls it"
        for paths, order in ((python, python_order), (scripts, shell_order))
        for path in paths
        for caller, function in order(path.read_text(encoding="utf-8"))
    ]
