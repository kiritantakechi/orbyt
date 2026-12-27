"""Router wall-clock synchronization against the test runner.

Because the sandbox internet provides no NTP server, the harness steps
the router's system clock after every boot and every VM snapshot
restore so X.509 and release timestamps validate against current time.
"""

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router

# Maximum allowed wall-clock skew in seconds after restoring a snapshot.
CLOCK_SKEW = 2.0
# Maximum SSH round-trip accepted immediately, sample count, and 1 s
# resolution allowance for BusyBox `date -s` integer seconds plus TCG
# timer drift.
CLOCK_ROUND_TRIP = 1.0
CLOCK_READINGS = 5
CLOCK_RESOLUTION = 1.0
# Read nanosecond wall-clock time via ucode because BusyBox `date`
# prints whole seconds only.
READ_CLOCK = "ucode -e 'printf(\"%d.%09d\", ...clock())'"


@dataclass(frozen=True, slots=True)
class ClockReading:
    """Measured clock offset (runner minus router) and round-trip."""

    offset: float
    round_trip: float


def _reading(router: Router) -> ClockReading:
    before = time.time()
    shown = float(router.run(READ_CLOCK))
    after = time.time()
    return ClockReading((before + after) / 2 - shown, after - before)


def read_clock(router: Router) -> ClockReading:
    """Measure how far the router's wall clock lags behind the runner.

    Samples up to ``CLOCK_READINGS`` times, returning the first sample
    within ``CLOCK_ROUND_TRIP`` or otherwise the lowest-RTT sample.
    """
    best = _reading(router)
    for _ in range(CLOCK_READINGS - 1):
        if best.round_trip <= CLOCK_ROUND_TRIP:
            break
        best = min(best, _reading(router), key=lambda reading: reading.round_trip)
    return best


def set_clock(router: Router) -> None:
    """Step the router's system clock to match the runner's wall clock.

    Applies the measured relative offset against the router's own clock
    so command delivery latency does not skew the target timestamp, then
    verifies the result with a second reading.
    """
    measured = read_clock(router)
    step = (
        "$(ucode -e 'let c = clock(); "
        f"print(int(c[0] + c[1] / 1e9 + {measured.offset:.3f} + 0.5))')"
    )
    router.run(f"date -s @{step} >/dev/null")
    checked = read_clock(router)
    precision = CLOCK_RESOLUTION + (measured.round_trip + checked.round_trip) / 2
    if abs(checked.offset) > precision:
        side = "behind" if checked.offset > 0 else "ahead of"
        msg = (
            f"the router's clock is {abs(checked.offset):.1f} s {side}"
            " the runner's after setting it, where its readings allow"
            f" {precision:.1f} s"
        )
        raise AssertionError(msg)
