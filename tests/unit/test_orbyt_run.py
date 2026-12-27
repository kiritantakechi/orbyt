"""Unit tests for the ``orbyt_run`` daemon supervision wrapper.

Exercises ``feed/utils/orbyt-run/files/orbyt-run.sh`` under POSIX ``sh``
with ``set -eu``, verifying setup and cleanup hooks, signal forwarding,
exit-status preservation, and force-kill timeouts.
"""

import signal
import subprocess

from orbyt_tests.model.repository import FEED_DIR
from orbyt_tests.model.shell import clean_environment

LIBRARY = FEED_DIR / "utils" / "orbyt-run" / "files" / "orbyt-run.sh"
# Wrapper matching production callers (set -eu, 1 s kill timeout).
WRAPPER = """\
set -eu
. "$LIBRARY"
setup() { echo setup; return "$SETUP"; }
clean() { echo clean; }
orbyt_run setup clean 1 sh -c "$DAEMON"
"""
# Loop that prints readiness and yields between signal traps.
WAITS = "echo waits; while :; do sleep 0.05; done"


def _run(daemon: str, *signals: signal.Signals, setup: int = 0) -> tuple[int, str]:
    """Run ``daemon`` under ``orbyt_run`` and return status and output.

    Sends the next signal in ``signals`` to the wrapper each time the
    daemon prints ``waits``. ``setup`` sets the ``setup`` return code.
    """
    remaining = list(signals)
    said: list[str] = []
    environment = clean_environment(
        LIBRARY=str(LIBRARY), SETUP=str(setup), DAEMON=daemon
    )
    with subprocess.Popen(
        ["sh", "-c", WRAPPER],
        stdout=subprocess.PIPE,
        encoding="utf-8",
        env=environment,
    ) as wrapper:
        assert wrapper.stdout is not None
        for line in wrapper.stdout:
            said.append(line.strip())
            if said[-1] == "waits" and remaining:
                wrapper.send_signal(remaining.pop(0))
        status = wrapper.wait()
    return status, " ".join(said)


def test_a_daemon_s_end_is_cleaned_up_after() -> None:
    assert _run("echo runs; exit 7") == (7, "clean setup runs clean")


def test_a_killed_daemon_is_cleaned_up_after() -> None:
    status = 128 + signal.SIGKILL
    assert _run("echo runs; kill -KILL $$") == (status, "clean setup runs clean")


def test_no_daemon_runs_after_a_setup_that_failed() -> None:
    assert _run("echo runs", setup=3) == (1, "clean setup clean")


def test_the_signals_reach_the_daemon() -> None:
    traps = "trap 'echo rereads; echo waits' HUP; trap 'echo ends; exit 5' TERM"
    steps = "clean setup waits rereads waits ends clean"
    ended = _run(f"{traps}; {WAITS}", signal.SIGHUP, signal.SIGTERM)
    assert ended == (5, steps)


def test_an_immediate_exit_on_sigterm_keeps_its_status() -> None:
    daemon = (
        "trap 'kill \"$idle\" 2>/dev/null || true; echo ends; exit 5' TERM; "
        'echo waits; sleep 60 >/dev/null 2>&1 & idle=$!; wait "$idle"'
    )
    assert _run(daemon, signal.SIGTERM) == (5, "clean setup waits ends clean")


def test_a_daemon_that_does_not_end_is_killed() -> None:
    daemon = f"trap 'echo stays; echo waits' TERM; {WAITS}"
    status, steps = _run(daemon, signal.SIGTERM, signal.SIGTERM)
    assert status == 128 + signal.SIGKILL
    assert steps == "clean setup waits stays waits stays waits clean"
