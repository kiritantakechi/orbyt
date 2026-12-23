"""Local repositories standing in for the upstreams of upstream.lock."""

from typing import TYPE_CHECKING

from orbyt_tests.model import git
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    from pathlib import Path

# Every repository of the lock, in its order.
NAMES = tuple(
    line.split()[0]
    for line in (REPO_DIR / "upstream.lock").read_text(encoding="utf-8").splitlines()
    if not line.startswith("#")
)


def commit(repository: Path, message: str) -> str:
    """Add one commit to a working repository; return its SHA."""
    with (repository / "log").open("a", encoding="utf-8") as log:
        log.write(f"{message}\n")
    git.run(repository, "add", "log")
    git.run(repository, "commit", "-q", "-m", message)
    return git.run(repository, "rev-parse", "HEAD")


def write_lock(directory: Path, lock: Path, pinned: dict[str, str]) -> None:
    """Write a lock of the upstreams in ``directory`` at ``pinned``."""
    lines = []
    for name in NAMES:
        repository = directory / name
        epoch = git.run(repository, "log", "-1", "--format=%ct", pinned[name])
        lines.append(f"{name} {repository} {pinned[name]} {epoch}")
    text = "# the upstreams\n" + "\n".join(lines) + "\n"
    lock.write_text(text, encoding="utf-8")


def make(directory: Path, commits: int) -> tuple[Path, dict[str, str]]:
    """Make the upstreams in ``directory``, of ``commits`` commits each.

    Return a lock of their first commits, and those.
    """
    first = {}
    for name in NAMES:
        repository = directory / name
        repository.mkdir()
        git.run(repository, "init", "-q", "-b", "main")
        first[name] = commit(repository, f"{name} 1")
        for number in range(2, commits + 1):
            commit(repository, f"{name} {number}")
    lock = directory / "upstream.lock"
    write_lock(directory, lock, first)
    return lock, first
