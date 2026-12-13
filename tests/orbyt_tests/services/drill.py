"""The upgrade drill (r4s-release-pipeline D5).

It is what a bump passes before it may merge.

The router as it booted (in CI's upgrade-drill job the latest stable
release, here this build) gets a configuration pushed with config-push;
then it syncs the signed candidate from the Releases stand-in with
orbyt-sync, upgrades to it with orbyt-update and reboots into the other
slot on trial. The drill passes when the health check confirms that slot
and the configuration is still there; a candidate that never passes the
health check is rolled back after the boot limit, and the drill fails.
"""

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from orbyt_tests.device.ab import BOOT_LIMIT, slot
from orbyt_tests.device.paths import health_check
from orbyt_tests.device.trust import trust_ca, trust_keys
from orbyt_tests.model import process
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.sandbox import releases
from orbyt_tests.sandbox.internet import RELEASES

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.keys import Keys
    from orbyt_tests.services.datapath import Online

ASSEMBLE = REPO_DIR / "scripts" / "release-assemble.sh"
# The candidate's repository at the Releases stand-in.
REPOSITORY = "orbyt/drill"
FAILING_CHECK = health_check("99-drill-fails")
# A health check quick enough for a drill that fails (r4s-ab-rollback
# D4). A drill that is to pass keeps the image's own limits, as a router
# upgrades with them: shortened, honk's start on CI's runners outlasted
# them, and the trial rolled back although nothing was wrong (the false
# rollback D5 warns of).
FAILING_HEALTH_LIMITS = frozendict({"total": 20, "interval": 5, "timeout": 5})
# A limit as the image sets it.
IMAGE_HEALTH_LIMIT = "$(uci -c /rom/etc/config get orbyt-ab.healthcheck.{name})"
SYNC_TIMEOUT = 600
DRILL_TIMEOUT = 3600
# What orbyt-update said, on the router: kept in RAM (/var), which the
# upgrade's reboot empties, for a drill whose upgrade never started.
UPDATE_LOG = "/var/log/orbyt-update.log"
# What the router's own console tells of a drill that ended neither way:
# the slot's state, orbyt-update's output, what still runs (the health
# check starts after every other service), the end of the log without
# tailscaled's chatter, and the addresses. CI's run 37126344220 had a
# trial slot that booted and then answered neither ssh nor the drill.
CONSOLE_REPORT = (
    f"orbyt-slot status; cat {UPDATE_LOG} 2>/dev/null; ps w | grep -v ' \\['"
    "; logread | grep -v tailscaled | tail -n 80; ip -o addr"
)


@dataclass(frozen=True, slots=True)
class Outcome:
    """How a drill ended.

    The slot it started from, the slot it ended on, confirmed or not.
    """

    base_slot: str
    slot: str
    confirmed: bool


def _console_report(router: Router) -> str:
    """Return CONSOLE_REPORT as the router's serial console answers it.

    If it does not answer, return why.
    """
    try:
        return router.console(CONSOLE_REPORT)
    except Exception as error:  # noqa: BLE001 # a report must not hide the drill's own failure
        return f"(no report: {error!r})"


def _status(router: Router) -> dict[str, str]:
    """Return orbyt-slot's status.

    The result is empty while the router cannot be reached.
    """
    listed = router.try_run("orbyt-slot status") or ""
    return dict(line.split(": ", 1) for line in listed.splitlines() if ": " in line)


@dataclass(slots=True)
class Drill:
    """A drill of one candidate on the router of ``online``.

    ``candidate`` holds the boards' signed builds, as the sign job hands
    them on.
    """

    online: Online
    candidate: Path
    keys: Keys | None
    pushed: dict[str, str] = field(default_factory=dict)
    published: str | None = None
    failing: bool = False

    def publish(self, workdir: Path) -> str:
        """Assemble the candidate and put it at the Releases stand-in.

        Return its tag.
        """
        if self.published is None:
            release = workdir / "candidate"
            boards = ",".join(path.name for path in self.candidate.iterdir())
            process.run(ASSEMBLE, self.candidate, release, "--boards", boards)
            # A candidate, whatever its manifests were signed as: the
            # router syncs it with --candidate, which takes either.
            self.published = releases.publish(
                self.online.network.layout.releases,
                REPOSITORY,
                release,
                prerelease=True,
            )
        return self.published

    def remember(self, pushed: Mapping[str, str]) -> None:
        """Record what the configuration push set.

        The drill finds it again after the upgrade.

        Each entry is a command on the router and what it prints for the
        pushed state.
        """
        self.pushed.update(pushed)

    def configuration_kept(self) -> bool:
        """Return whether every recorded command prints as it did.

        That is what it printed for the push.
        """
        router = self.online.router
        return all(
            router.run(f"{{ {command}; }} 2>&1 || true") == printed
            for command, printed in self.pushed.items()
        )

    def register_failing_check(self) -> None:
        """Have the candidate's health check fail on every boot.

        The registration is kept through the upgrade.
        """
        self.online.router.run(
            f"printf '#!/bin/sh\\nexit 1\\n' >{FAILING_CHECK}"
            f" && chmod +x {FAILING_CHECK}"
            f" && echo {FAILING_CHECK} >>/etc/sysupgrade.conf"
        )
        self.failing = True

    def run(self, workdir: Path | None = None) -> Outcome:
        """Sync the candidate and upgrade to it.

        Wait for the confirmation or the rollback.
        """
        router = self.online.router
        tag = self.publish(workdir or self.candidate.parent)
        base = slot(router)
        # The sandbox's CA is no configuration of the router's, and an
        # earlier drill's upgrade kept none of it.
        trust_ca(router, self.online.network.layout.pki)
        if self.keys is not None:
            # The slot booted from an image of this build, which trusts
            # the build's own keys: in their place the test's release
            # keys, as a release image trusts the release keys.
            trust_keys(router, self.keys)
        limits = " && ".join(
            f"uci set orbyt-ab.healthcheck.{name}="
            + (str(value) if self.failing else IMAGE_HEALTH_LIMIT.format(name=name))
            for name, value in FAILING_HEALTH_LIMITS.items()
        )
        router.run(
            f"{limits} && uci set orbyt-sync.main.api=https://{RELEASES[0]}"
            f" && uci set orbyt-sync.main.repository={REPOSITORY} && uci commit"
        )
        synced = router.run("orbyt-sync --candidate", timeout=SYNC_TIMEOUT)
        if f"{tag} is current" not in synced:
            msg = f"orbyt-sync did not take the candidate {tag}: {synced}"
            raise AssertionError(msg)
        console = router.emulator.console
        since = console.mark()
        router.detach(f"orbyt-update >{UPDATE_LOG} 2>&1")
        # The other slot boots on trial: it is confirmed, or U-Boot
        # rolls back after the boot limit.
        rolled_back = re.compile(rf"Bootlimit \({BOOT_LIMIT}\) exceeded")

        def ended() -> bool:
            if rolled_back.search(console.text(since)):
                return True
            status = _status(router)
            return (
                status.get("slot") not in {None, base}
                and status.get("state") == "confirmed"
            )

        until(
            ended,
            timeout=DRILL_TIMEOUT,
            every=5,
            what=f"end of the drill of {tag}, confirmed or rolled back",
            notes=lambda: [f"the router's console:\n{_console_report(router)}"],
        )
        router.wait_ready()
        self.online.reconnected()
        status = _status(router)
        running = slot(router)
        return Outcome(
            base, running, running != base and status.get("state") == "confirmed"
        )
