"""A daemon between its wrapper's setup and its cleaning.

(feed/utils/orbyt-run/files/orbyt-run.sh)

The function runs in the host's sh. The wrapper and the daemon say each
step they take on the same standard output.
"""

import signal
import subprocess

from orbyt_tests.model.repository import FEED_DIR
from orbyt_tests.model.shell import clean_environment

LIBRARY = FEED_DIR / "utils" / "orbyt-run" / "files" / "orbyt-run.sh"
# A daemon that does not end is killed 1 s after it was told to.
WRAPPER = """
. "$LIBRARY"
setup() { echo setup; return "$SETUP"; }
clean() { echo clean; }
orbyt_run setup clean 1 sh -c "$DAEMON"
"""
# A daemon that waits for signals: after each it traps, too.
WAITS = "echo waits; while :; do sleep 0.05; done"


def _run(daemon: str, *signals: signal.Signals, setup: int = 0) -> tuple[int, str]:
    """Run ``daemon``, a script, and return the status and the steps.

    The wrapper is sent one of ``signals`` each time the daemon says
    that it waits. ``setup`` is the status its setup returns.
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


def test_a_daemon_that_does_not_end_is_killed() -> None:
    daemon = f"trap 'echo stays; echo waits' TERM; {WAITS}"
    status, steps = _run(daemon, signal.SIGTERM, signal.SIGTERM)
    assert status == 128 + signal.SIGKILL
    assert steps == "clean setup waits stays waits stays waits clean"
