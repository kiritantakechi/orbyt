"""testing/harness: waits and commands that say what they waited for."""

import re
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Callable

CAPABILITY = "testing/harness"
# Every kind of empty answer a probe may give while its condition does
# not hold.
EMPTY_ANSWERS = (None, False, 0, "", (), frozenset())


def _answers(*answers: object) -> Callable[[], object]:
    """Return a probe that gives ``answers`` one by one.

    Then it gives the last one forever.
    """
    remaining = list(answers)
    return lambda: remaining.pop(0) if len(remaining) > 1 else remaining[0]


@spec(CAPABILITY, "Waiting for a condition", "A probe answers empty first")
def test_a_wait_goes_on_through_empty_answers() -> None:
    assert (
        until(_answers("", [], "listening"), timeout=5, what="an answer", every=0)
        == "listening"
    )


@spec(CAPABILITY, "Waiting for a condition", "No answer within the time limit")
def test_a_wait_without_an_answer_names_what_it_waited_for() -> None:
    with pytest.raises(TimeoutError, match=re.escape("no listener within 0.2 s")):
        until(_answers(*EMPTY_ANSWERS), timeout=0.2, what="listener", every=0.01)


@spec(CAPABILITY, "Each wait has one form", "A wait that names its diagnostics")
def test_a_wait_past_its_limit_carries_what_its_caller_reports() -> None:
    with pytest.raises(
        TimeoutError, match=r"(?s)no listener within 0\.2 s.*ports: none"
    ):
        until(
            lambda: None,
            timeout=0.2,
            every=0.01,
            what="listener",
            notes=lambda: ["ports: none"],
        )

    def unreachable() -> list[str]:
        msg = "router gone"
        raise OSError(msg)

    # A report that fails says so, and the timeout stays the failure.
    with pytest.raises(
        TimeoutError, match=r"the report failed: OSError\('router gone'\)"
    ):
        until(lambda: None, timeout=0, what="listener", notes=unreachable)


@spec(
    CAPABILITY,
    "A failed command shows its output",
    "A command expected to fail fails otherwise",
)
def test_a_failed_command_carries_what_it_said() -> None:
    # The refusal a test expects, named by what the command said.
    with pytest.raises(subprocess.CalledProcessError, match="connection refused"):
        process.run("sh", "-c", "echo connection refused >&2; exit 1")
    # A timeout instead is no refusal, and its report shows what the
    # command said until then.
    with pytest.raises(subprocess.TimeoutExpired, match="still connecting"):
        process.run("sh", "-c", "echo still connecting; exec sleep 5", timeout=0.5)
    # A command that may fail hands back how it ended and what it said.
    ended = process.result("sh", "-c", "echo out; echo err >&2; exit 3")
    assert (ended.returncode, ended.stdout, ended.stderr) == (3, "out\n", "err\n")
