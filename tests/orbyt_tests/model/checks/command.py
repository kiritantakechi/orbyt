"""code-check: run one of the repository's own checks.

``just check <name>`` runs it (scripts/check.sh). It prints what the
check finds, a line for each problem, and fails when there is any.
"""

import argparse
import sys
from typing import TYPE_CHECKING

from orbyt_tests.model.checks import (
    boards,
    forbidden,
    modules,
    order,
    paths,
    skeleton,
    ucode,
)

if TYPE_CHECKING:
    from collections.abc import Callable

CHECKS: frozendict[str, Callable[[], list[str]]] = frozendict(
    {
        "board-schema": boards.problems,
        "forbidden-patterns": forbidden.problems,
        "modules": modules.problems,
        "order": order.problems,
        "paths": paths.problems,
        "skeleton": skeleton.problems,
        "ucode": ucode.problems,
    }
)


def main(argv: list[str] | None = None) -> int:
    """Run the check that ``argv`` names; print what it finds."""
    parser = argparse.ArgumentParser(
        prog="code-check", description=__doc__.splitlines()[0]
    )
    parser.add_argument("check", choices=CHECKS)
    args = parser.parse_args(argv)
    problems = CHECKS[args.check]()
    sys.stderr.write("".join(f"error: {problem}\n" for problem in problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
