"""storage/data-disk: the data disk's read-only snapshots.

Taken by hand and by the daily job, for which the tests move the
router's clock from day to day, off the network.
"""

import re
import time
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.paths import CRONTAB
from orbyt_tests.device.storage import (
    BTRFS_FAILS,
    MOUNT,
    SNAPSHOTS,
    SNAPSHOTTED,
    failing_btrfs,
)
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk

CAPABILITY = "storage/data-disk"
SERVICES_DOC = REPO_DIR / "docs" / "services.md"
KEEP_DAYS = 7
DAYS_RUN = 9  # more than eight days
# The days the system stays off, more than the snapshots' week.
DAYS_OFF = 10
CRON_TIMEOUT = 90
# How long a line logged takes to reach the system log.
LOGGED_TIMEOUT = 10


@pytest.fixture
def mounted(module_router: Router, data_disk: Disk) -> Router:
    """Return the module's router, its data disk in, without a snapshot.

    Those of the test before may be of days still to come, which count
    as the most recent.
    """
    del data_disk  # mounted for the module
    module_router.run(
        f"for s in {SNAPSHOTS}/*/*; "
        'do [ ! -d "$s" ] || btrfs -q subvolume delete "$s"; done'
    )
    return module_router


def _kept(router: Router) -> dict[str, list[str]]:
    """Return the days of each snapshotted subvolume's snapshots."""
    return {
        subvolume: [
            path.rsplit("/", 1)[1][:8]
            for path in router.run(f"orbyt-snap list {subvolume}").splitlines()
        ]
        for subvolume in SNAPSHOTTED
    }


def _is_cron_at_work(router: Router) -> bool:
    """Return whether a job of cron's runs, a child of crond."""
    return router.returncode('pgrep -P "$(pidof crond)" >/dev/null') == 0


@spec(CAPABILITY, "Periodic read-only snapshots", "Manual snapshot")
def test_a_manual_snapshot_is_read_only_and_timed(mounted: Router) -> None:
    before = int(mounted.run("date +%s"))
    taken = mounted.run("orbyt-snap now").splitlines()
    after = int(mounted.run("date +%s"))
    assert [path.split("/")[-2] for path in taken] == list(SNAPSHOTTED)
    for path in taken:
        at = datetime.strptime(path.rsplit("/", 1)[1], "%Y%m%dT%H%M%SZ").replace(
            tzinfo=UTC
        )
        assert before <= at.timestamp() <= after, path
        assert mounted.run(f"btrfs property get -ts {path} ro") == "ro=true"
    assert set(mounted.run("orbyt-snap list").splitlines()) >= set(taken)


def _documented_restore() -> str:
    """Return docs/services.md's commands for restoring a file."""
    text = SERVICES_DOC.read_text(encoding="utf-8")
    section = text.split("### Restore a file from a snapshot", 1)[1]
    block = re.search(r"```sh\n(.*?)```", section, re.DOTALL)
    assert block is not None
    return str(block.group(1))


@spec(CAPABILITY, "Periodic read-only snapshots", "Restore a file from a snapshot")
def test_restore_a_file(mounted: Router) -> None:
    commands = _documented_restore()
    (file,) = re.findall(r"^file=(\S+)$", commands, re.MULTILINE)
    content = f"{time.time_ns()}"
    path = f"{MOUNT}/shares/{file}"
    mounted.run(
        f"mkdir -p {path.rsplit('/', 1)[0]} && echo {content} >{path} && orbyt-snap now"
    )
    mounted.run(f"rm {path}")
    mounted.run(commands)
    assert mounted.run(f"cat {path}") == content


@spec(CAPABILITY, "Periodic read-only snapshots", "Expired snapshots are pruned")
def test_expired_snapshots_are_pruned(mounted: Router) -> None:
    today = datetime.fromtimestamp(int(mounted.run("date +%s")), UTC).date()
    dates = [today + timedelta(days=day) for day in range(1, DAYS_RUN + 1)]
    days = [f"{date:%Y%m%d}" for date in dates]
    try:
        for date, day in zip(dates, days, strict=True):
            # Half a minute before the daily job (03:17). cron starts
            # afresh at the new time and runs a job only when its minute
            # begins, never late: a restart still running at 03:17:00 on
            # a busy emulator would miss it.
            mounted.run(
                f"date -u -s '{date} 03:16:30' >/dev/null && /etc/init.d/cron restart"
            )
            until(
                # Both of the job's commands: taken, and then pruned.
                lambda d=day: (
                    d in _kept(mounted)["shares"] and not _is_cron_at_work(mounted)
                ),
                timeout=CRON_TIMEOUT,
                what=f"the daily job of {date} done",
            )
    finally:
        mounted.run(
            f"date -u -s @{int(time.time())} >/dev/null && /etc/init.d/cron restart"
        )
    assert _kept(mounted) == dict.fromkeys(SNAPSHOTTED, days[-KEEP_DAYS:])


@spec(
    CAPABILITY,
    "Pruning leaves other snapshots alone",
    "A snapshot an administrator took under a name of their own",
)
def test_pruning_leaves_an_administrator_s_own_snapshot(mounted: Router) -> None:
    # Before every day's by its name.
    own = "0-before-the-move"
    days = [f"202001{day:02}T031700Z" for day in range(1, KEEP_DAYS + 2)]
    of_shares = f"{SNAPSHOTS}/shares"
    mounted.run(
        f"mkdir -p {of_shares} && for name in {own} {' '.join(days)}; do"
        f' btrfs -q subvolume snapshot -r {MOUNT}/shares "{of_shares}/$name"'
        " || exit 1; done && orbyt-snap prune"
    )
    assert mounted.run("orbyt-snap list shares").splitlines() == [
        f"{of_shares}/{name}" for name in (own, *days[-KEEP_DAYS:])
    ]


def _daily_job(router: Router) -> str:
    """Return the daily job's command, as root's crontab runs it."""
    (job,) = [
        line.split(maxsplit=5)[5]
        for line in router.run(f"cat {CRONTAB}").splitlines()
        if "orbyt-snap" in line
    ]
    return job


@spec(CAPABILITY, "Periodic read-only snapshots", "Daily job that fails")
def test_a_daily_job_that_fails_says_why_in_the_log(mounted: Router) -> None:
    mounted.run(f"export PATH={failing_btrfs(mounted)}:$PATH; {_daily_job(mounted)}")
    mounted.wait_logged(BTRFS_FAILS, by="orbyt-snap", timeout=LOGGED_TIMEOUT)


@spec(CAPABILITY, "Periodic read-only snapshots", "Snapshots after a long time off")
def test_snapshots_outlast_a_long_time_off(mounted: Router) -> None:
    job = _daily_job(mounted)
    today = datetime.fromtimestamp(int(mounted.run("date +%s")), UTC).date()
    dates = [today + timedelta(days=day) for day in range(1, KEEP_DAYS + 1)]
    back = dates[-1] + timedelta(days=DAYS_OFF + 1)
    try:
        for date in [*dates, back]:
            # Off the job's own minute, so that cron does not run it
            # meanwhile.
            mounted.run(
                f"date -u -s '{date} 04:00:00' >/dev/null && {job}", timeout=120
            )
    finally:
        mounted.run(f"date -u -s @{int(time.time())} >/dev/null")
    days = [f"{date:%Y%m%d}" for date in [*dates[-(KEEP_DAYS - 1) :], back]]
    assert _kept(mounted) == dict.fromkeys(SNAPSHOTTED, days)
