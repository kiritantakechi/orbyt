"""End-to-end A/B firmware upgrade, rollback, and fresh-install drill.

Pushes a full configuration via ``config-push`` to the running router,
syncs a signed release candidate from the Releases stand-in via
``orbyt-sync``, upgrades into the alternate slot via ``orbyt-update``,
and verifies either trial-boot confirmation with preserved state or
automatic U-Boot rollback after ``BOOT_LIMIT`` failed healthchecks. A
confirmed candidate is then factory-reset, re-adopted, and re-pushed to
verify parity between an upgraded system and a fresh installation.
"""

import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from orbyt_tests.device.ab import BOOT_LIMIT, slot
from orbyt_tests.device.paths import health_check
from orbyt_tests.device.state import State, settled_state
from orbyt_tests.device.storage import adopt, wait_mounted
from orbyt_tests.device.trust import trust_ca, trust_keys
from orbyt_tests.model import process
from orbyt_tests.model.poll import until
from orbyt_tests.model.publishing import ASSEMBLE
from orbyt_tests.sandbox import releases
from orbyt_tests.sandbox.internet import RELEASES

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk
    from orbyt_tests.model.keys import Keys
    from orbyt_tests.services.config import ConfigRepository
    from orbyt_tests.services.online import Online

# Candidate repository slug on the GitHub Releases stand-in.
REPOSITORY = "orbyt/drill"
FAILING_CHECK = health_check("99-drill-fails")
# Sysupgrade preservation list configured by the administrator.
KEPT_FILES = "/etc/sysupgrade.conf"
# Shortened healthcheck timeouts used only for deliberate rollback
# drills; passing drills retain the shipped defaults so slower daemon
# startups under emulation do not trigger spurious rollbacks.
HEALTH_LIMITS = "/etc/config/orbyt-ab"
FAILING_HEALTH_LIMITS = frozendict({"total": 20, "interval": 5, "timeout": 5})
SYNC_TIMEOUT = 600
DRILL_TIMEOUT = 3600
# Erase the active slot's overlay and reboot into the same slot.
FACTORY_RESET = "firstboot -y && reboot"
# UCI options generated randomly on first boot and masked during parity
# comparisons between upgraded and freshly installed systems.
GENERATED = frozendict(
    {
        "network.globals.ula_prefix": "a random prefix of RFC 4193 for the LAN",
    }
)
# Ephemeral /var log capturing orbyt-update output if an upgrade aborts
# before rebooting.
UPDATE_LOG = "/var/log/orbyt-update.log"
# Serial-console diagnostic dump collected when a drill times out.
CONSOLE_REPORT = (
    f"orbyt-slot status; cat {UPDATE_LOG} 2>/dev/null; ps w | grep -v ' \\['"
    "; logread | grep -v tailscaled | tail -n 80; ip -o addr"
)


@dataclass(frozen=True, slots=True)
class Outcome:
    """Drill outcome: starting slot, final slot, and confirmation."""

    base_slot: str
    slot: str
    confirmed: bool


def _console_report(router: Router) -> str:
    """Run ``CONSOLE_REPORT`` on the serial console, catching errors."""
    try:
        return router.console(CONSOLE_REPORT)
    except Exception as error:  # noqa: BLE001 # diagnostics must not mask timeout
        return f"(no report: {error!r})"


def _status(router: Router) -> dict[str, str]:
    """Return ``orbyt-slot status`` map, or ``{}`` if unreachable."""
    listed = router.try_run("orbyt-slot status") or ""
    return dict(line.split(": ", 1) for line in listed.splitlines() if ": " in line)


# Mutable: publish() and push() record candidate and pushed state.
@dataclass(slots=True)
class Drill:
    """Upgrade and fresh-install drill for a signed candidate build."""

    online: Online
    candidate: Path
    keys: Keys | None
    disk: Disk
    repository: ConfigRepository | None = None
    pushed: dict[str, str] = field(default_factory=dict)
    published: str | None = None

    def publish(self, workdir: Path) -> str:
        """Assemble ``candidate`` and publish it to the stand-in."""
        if self.published is None:
            release = workdir / "candidate"
            boards = ",".join(path.name for path in self.candidate.iterdir())
            process.run(ASSEMBLE, self.candidate, release, "--boards", boards)
            self.published = releases.publish(
                self.online.network.layout.releases,
                REPOSITORY,
                release,
                prerelease=True,
            )
        return self.published

    def push(self, repository: ConfigRepository, pushed: Mapping[str, str]) -> None:
        """Push ``repository`` and record ``pushed`` expectations."""
        router = self.online.router
        result = repository.push(router.address, router.key)
        if result.returncode != 0:
            msg = f"the configuration's push failed:\n{result.stderr}"
            raise AssertionError(msg)
        self.repository = repository
        self.pushed.update(pushed)

    def is_configuration_kept(self) -> bool:
        """Return whether recorded commands match post-push output."""
        router = self.online.router
        return all(
            router.run(f"{{ {command}; }} 2>&1 || true") == printed
            for command, printed in self.pushed.items()
        )

    @contextmanager
    def failing_check(self) -> Generator[None]:
        """Install a failing healthcheck with short limits in block."""
        router = self.online.router
        limits = " && ".join(
            f"uci set orbyt-ab.healthcheck.{name}={value}"
            for name, value in FAILING_HEALTH_LIMITS.items()
        )
        router.run(
            f"printf '#!/bin/sh\\nexit 1\\n' >{FAILING_CHECK}"
            f" && chmod +x {FAILING_CHECK}"
            f" && echo {FAILING_CHECK} >>{KEPT_FILES}"
            f" && {limits} && uci commit orbyt-ab"
        )
        try:
            yield
        finally:
            router.run(
                f"rm {FAILING_CHECK} && sed -i '\\#^{FAILING_CHECK}$#d' {KEPT_FILES}"
                f" && cp /rom{HEALTH_LIMITS} {HEALTH_LIMITS}"
            )

    def state(self) -> State:
        """Return settled router state with ``GENERATED`` masked."""
        return settled_state(self.online.router, GENERATED)

    def _prepare(self) -> None:
        """Set sandbox CA, release keys, and ``orbyt-sync`` source."""
        router = self.online.router
        trust_ca(router, self.online.network.layout.pki)
        if self.keys is not None:
            trust_keys(router, self.keys)
        router.run(
            f"uci set orbyt-sync.main.api=https://{RELEASES[0]}"
            f" && uci set orbyt-sync.main.repository={REPOSITORY}"
            " && uci commit orbyt-sync"
        )

    def install_fresh(self) -> None:
        """Factory-reset the confirmed slot and replay full setup.

        Replays SSH key authorization, release key installation, PPPoE
        dial-in, DNS rebind exemptions, sandbox CA trust, data-disk
        adoption, and ``config-push`` in the same order as the base
        system.
        """
        if self.repository is None:
            msg = "the drill pushed no configuration to install again"
            raise ValueError(msg)
        router = self.online.router
        router.reboot(FACTORY_RESET)
        router.authorize()
        if self.keys is not None:
            trust_keys(router, self.keys)
        self.online.dial_again()
        self.online.let_internet_through()
        trust_ca(router, self.online.network.layout.pki)
        if (code := adopt(router, self.disk)) != 0:
            msg = f"orbyt-data adopt exited {code}"
            raise AssertionError(msg)
        wait_mounted(router)
        self.push(self.repository, {})
        self._prepare()

    def run(self, workdir: Path | None = None) -> Outcome:
        """Sync the candidate and upgrade to it.

        Wait for the confirmation or the rollback.
        """
        router = self.online.router
        tag = self.publish(workdir or self.candidate.parent)
        base = slot(router)
        self._prepare()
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

        def has_ended() -> bool:
            if rolled_back.search(console.text(since)):
                return True
            status = _status(router)
            return (
                status.get("slot") not in {None, base}
                and status.get("state") == "confirmed"
            )

        until(
            has_ended,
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
