"""build/ci: the check main's rules require, from a run's results."""

import itertools

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR

CAPABILITY = "build/ci"
DRILL_CHECK = REPO_DIR / "scripts" / "drill-check.sh"
# How a job of a run may end.
RESULTS = ("success", "failure", "cancelled", "skipped")
# How signing and its builds' drill end in a run that passes.
SIGNED = (("success", "success"), ("skipped", "skipped"))


@spec(CAPABILITY, "The workflows run recipes", "The drill check's decision")
def test_the_drill_check_decides_from_the_results() -> None:
    passed = {
        results
        for results in itertools.product(RESULTS, repeat=3)
        if process.result(DRILL_CHECK, *results).returncode == 0
    }
    assert passed == {("success", *signed) for signed in SIGNED}
