"""Waiting for a condition, and watching one hold.

The two ways a test spends time on the router: ``until`` waits for
something to become so, ``holds`` checks that something stays so for a
while. A bare sleep only paces: a gap between connections, a window a
count is taken over.
"""

import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable


def _report(error: TimeoutError, notes: Callable[[], Iterable[str]]) -> None:
    """Add the report of ``notes`` to ``error``, whatever it does."""
    try:
        for note in notes():
            error.add_note(note)
    except Exception as failure:  # noqa: BLE001 # a report must not hide the timeout
        error.add_note(f"(the report failed: {failure!r})")


def until[T](
    probe: Callable[[], T | None],
    *,
    what: str,
    timeout: float,
    every: float = 1,
    notes: Callable[[], Iterable[str]] | None = None,
) -> T:
    """Call ``probe`` until it answers with content; return that answer.

    An empty answer is no answer yet, as Python's truth testing reads
    it: None, False, zero, an empty string or collection alike, so that
    a probe means what it would mean in a condition. A probe that
    reports an empty value as its result returns something with content
    instead, such as a comparison.

    Waits that share a budget pass what is left of it as ``timeout``.
    Past it, a TimeoutError says what was awaited, with what ``notes``
    reports then (test-hygiene D2). A probe that raises stops the wait:
    probes catch what they expect themselves.
    """
    limit = max(timeout, 0.0)
    deadline = time.monotonic() + limit
    while not (result := probe()):
        if time.monotonic() > deadline:
            error = TimeoutError(f"no {what} within {round(limit, 1):g} s")
            if notes is not None:
                _report(error, notes)
            raise error
        time.sleep(every)
    return result


def holds(
    probe: Callable[[], object],
    *,
    what: str,
    during: float,
    every: float = 1,
) -> None:
    """Check that ``probe`` keeps answering for ``during`` seconds.

    ``until``'s counterpart: a claim that something stays so, a service
    that keeps answering or a program that waits and asks nothing, is
    checked throughout the time it covers, not once at its end. The
    probe answers as ``until``'s does, and is called at the start and at
    the end at least. Its first empty answer is an AssertionError that
    says what ended and when; a probe that raises stops the watch.
    """
    limit = max(during, 0.0)
    start = time.monotonic()
    deadline = start + limit
    while probe():
        left = deadline - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(every, left))
    held = round(time.monotonic() - start, 1)
    msg = f"{what} ended after {held:g} s of {round(limit, 1):g}"
    raise AssertionError(msg)
