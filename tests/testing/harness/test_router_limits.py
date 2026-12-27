"""testing/harness: what bounds the harness's work on the router."""

import re
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from orbyt_tests.device.emu import Emulator
    from orbyt_tests.device.router import Router

CAPABILITY = "testing/harness"
# A detached command that ends without triggering the awaited reboot.
NEVER_REBOOTING = "this command ends without a reboot"
# A lock held by a child process of a timed-out command.
LOCK = scratch("orbyt-test.lock")
COMMAND_LIMIT = 3.0
LOCK_FREED = 10.0
# Longer than interactive login startup on a loaded host, including zsh.
LOGIN_LIMIT = 90.0
# Write-rate cap applied before injecting an exception mid-throttle.
SLOWED_WRITES = 1 << 20


@spec(
    CAPABILITY,
    "A reboot that does not come names its command",
    "A reboot that does not come",
)
def test_a_reboot_that_does_not_come_names_its_command(router: Router) -> None:
    previous_boot = router.boot_id()
    command = f"echo '{NEVER_REBOOTING}'; exit 3"
    router.detach(command)
    with pytest.raises(TimeoutError, match="no reboot of the router") as raised:
        router.wait_rebooted(previous_boot, timeout=10)
    command_note, output_note, console_note = raised.value.__notes__
    assert command_note == f"the reboot was to follow: {command}"
    assert output_note == f"its output, at {router.address}:\n{NEVER_REBOOTING}"
    assert console_note.startswith("the console since:")


@spec(
    CAPABILITY,
    "Commands on the router end with their time limit",
    "A command that overruns its time limit",
)
def test_a_command_past_its_time_limit_ends_on_the_router(router: Router) -> None:
    command = f"flock {LOCK} sleep 600 & wait"
    message = f"{command!r} did not finish within {COMMAND_LIMIT:g} s"
    with pytest.raises(TimeoutError, match=re.escape(message)):
        router.run(command, timeout=COMMAND_LIMIT)
    until(
        lambda: router.returncode(f"flock -n {LOCK} true") == 0,
        timeout=LOCK_FREED,
        what="the lock free",
    )


@spec(
    CAPABILITY,
    "Commands on the router end with their time limit",
    "A login session that does not end",
)
def test_a_login_past_its_time_limit_shows_what_it_printed(router: Router) -> None:
    message = f"the login session did not end within {LOGIN_LIMIT:g} s"
    with pytest.raises(TimeoutError, match=re.escape(message)) as raised:
        router.login("echo session-started; sleep 600\n", timeout=LOGIN_LIMIT)
    assert "session-started" in str(raised.value)


def _fail_while_slowed(emulator: Emulator) -> None:
    with emulator.throttled_writes(SLOWED_WRITES):
        msg = f"failed with writes limited to {emulator.write_limit()} B/s"
        raise RuntimeError(msg)


@spec(
    CAPABILITY,
    "What a test sets up, it takes down",
    "A test that fails while writes are slowed",
)
def test_writes_are_unlimited_after_a_failure(router: Router) -> None:
    with pytest.raises(RuntimeError, match=f"limited to {SLOWED_WRITES} B/s"):
        _fail_while_slowed(router.emulator)
    assert router.emulator.write_limit() == 0
