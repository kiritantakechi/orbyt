"""Waiting for a condition and watching one hold.

(orbyt_tests.model.poll)

Each is timed in hundredths of a second, so that the unit tests stay
fast; the router's waits use seconds.
"""

import itertools

import pytest

from orbyt_tests.model.poll import holds, until

STEP = 0.01


def test_a_wait_returns_the_first_answer_with_content() -> None:
    answers = iter([None, "", 0, "ready"])
    assert (
        until(lambda: next(answers), what="an answer", timeout=1, every=STEP) == "ready"
    )


def test_a_wait_past_its_timeout_says_what_it_awaited() -> None:
    with pytest.raises(TimeoutError, match=r"^no answer within 0\.2 s") as raised:
        until(
            lambda: None,
            what="answer",
            timeout=0.2,
            every=STEP,
            notes=lambda: ["seen"],
        )
    assert raised.value.__notes__ == ["seen"]


def test_a_condition_that_holds_is_watched_to_the_end() -> None:
    calls = itertools.count(1)
    holds(lambda: next(calls), what="the service", during=0.05, every=STEP)
    assert next(calls) > 2


def test_a_condition_that_ends_fails_the_watch_at_once() -> None:
    answers = iter([True, True, False])
    with pytest.raises(AssertionError, match=r"^the service ended after \S+ s of 5$"):
        holds(lambda: next(answers), what="the service", during=5, every=STEP)
