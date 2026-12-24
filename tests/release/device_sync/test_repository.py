"""release/device-sync: the router's local repository in use.

apk installs from it and an upgrade takes its image, with the WAN down
or up; LuCI's page shows it, syncs it and upgrades from it.
"""

import shlex
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.ab import (
    VALIDATION_LIMIT,
    boot_area_sha256,
    other,
    slot,
    slot_sha256,
    wait_confirmed,
)
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.paths import CRONTAB, scratch
from orbyt_tests.device.storage import wait_mounted
from orbyt_tests.model.poll import until
from orbyt_tests.services import sync
from orbyt_tests.services.sync import LOCAL, UPGRADE

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.boards import Board
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.services.sync import Releases

CAPABILITY = "release/device-sync"
# A kmod of the build that the image does not carry, and its module.
KMOD = ("kmod-dummy", "dummy")
# The byte a tampered image has changed.
TAMPERED = 1 << 20
# The first boot script that writes the daily sync's line, as a new
# slot runs it, and the line at a time of the administrator's.
SYNC_DEFAULTS = "/rom/etc/uci-defaults/82-orbyt-sync"
MOVED = "7 3 * * * /usr/sbin/orbyt-sync 2>&1 | logger -t orbyt-sync"
# sysupgrade's copy of the image in the router's memory.
COPY = "/tmp/sysupgrade.img"  # noqa: S108 # a path on the router
# An upgrade as the page and the command see one: its lock held, until
# the test writes to a FIFO.
UPGRADE_HELD = scratch("upgrade-held")
UPGRADES = f"flock /var/lock/orbyt-update.lock sh -c 'read -r _ <{UPGRADE_HELD}'"
LOCK_TIMEOUT = 30
# How long an upgrade from the page may take to write the slot and boot
# it.
UPGRADE_TIMEOUT = 900
# A sysupgrade whose request to procd ends as ubus's do that waited too
# long, the copy of the image made; and how long orbyt-update may take
# to get there.
UNANSWERED = f"#!/bin/sh\n: >{COPY}\nexit 7\n"
UNANSWERED_SECONDS = 30


@spec(CAPABILITY, "apk uses the local repository", "Install a kmod with WAN down")
def test_a_kmod_installs_with_the_wan_down(repository: Releases) -> None:
    router = repository.router
    repository.synced()
    assert router.returncode(f"apk info -e {KMOD[0]}") != 0, "the image carries it"
    router.run("ifdown wan")
    try:
        router.run(f"apk add {KMOD[0]}", timeout=120)
        router.run(f"modprobe {KMOD[1]}")
        assert KMOD[1] in router.run("cut -d' ' -f1 /proc/modules").split()
    finally:
        router.run(f"rmmod {KMOD[1]}; apk del {KMOD[0]}; ifup wan")
        repository.online.reconnected()


def _flip_a_bit(router: Router, path: str, at: int) -> None:
    """Change one byte of a file on the router: one bit of it."""
    router.run(
        'ucode -e \'let f = require("fs").open(ARGV[0], "r+"), at = +ARGV[1];'
        " f.seek(at); let b = ord(f.read(1)); f.seek(at);"
        " f.write(chr(b ^ 1)); f.close();'"
        f" -- {path} {at}"
    )


@spec(CAPABILITY, "Upgrade from local files", "Tampered image")
def test_a_tampered_image_is_refused(repository: Releases, build_output: Path) -> None:
    router = repository.router
    repository.synced()
    image = router.run(f"ls {LOCAL}/current/{UPGRADE}")
    slots = {which: slot_sha256(router, which) for which in ("a", "b")}
    written = (slot(router), slots, boot_area_sha256(router))
    router.run(f"cp {image} {image}.whole")
    (unsigned,) = build_output.glob(UPGRADE)
    try:
        _flip_a_bit(router, image, TAMPERED)
        tampered = router.run("orbyt-update 2>&1 || true", timeout=VALIDATION_LIMIT)
        assert "Image check failed" in tampered, tampered
        # An image without a signature is refused as well: this build's
        # own.
        router.put(unsigned, image)
        refused = router.run("orbyt-update 2>&1 || true", timeout=VALIDATION_LIMIT)
        assert "Image check failed" in refused, refused
        assert router.returncode(f"test -e {COPY}") != 0
    finally:
        router.run(f"mv {image}.whole {image}")
    slots = {which: slot_sha256(router, which) for which in ("a", "b")}
    assert (slot(router), slots, boot_area_sha256(router)) == written


@spec(CAPABILITY, "Upgrade from local files", "Another image beside the release's")
def test_the_upgrade_takes_the_manifest_s_image(repository: Releases) -> None:
    router = repository.router
    repository.synced()
    (image,) = router.run(f"ls {LOCAL}/current/{UPGRADE}").split()
    # A validly signed image, as another release's would be, under a
    # name that sorts after the release's own.
    beside = f"{LOCAL}/current/targets/zz-sysupgrade.tar.gz"
    router.run(f"cp {image} {beside}")
    try:
        said = router.run("orbyt-update -T 2>&1", timeout=VALIDATION_LIMIT)
    finally:
        router.run(f"rm -f {beside}")
    assert f"orbyt-update: {image}" in said.splitlines(), said
    # A check alone reads the image where it lies.
    assert router.returncode(f"test -e {COPY}") != 0


@spec(CAPABILITY, "Upgrade from local files", "A request that nobody answers")
def test_an_upgrade_without_an_answer_keeps_its_image(repository: Releases) -> None:
    router = repository.router
    repository.synced()
    directory = scratch("unanswered")
    router.run(
        f"mkdir {directory} && printf {shlex.quote(UNANSWERED)}"
        f" >{directory}/sysupgrade && chmod +x {directory}/sysupgrade"
    )
    try:
        # orbyt-update waits for the router to go down until its time
        # here is up.
        router.run(
            f"PATH={directory}:$PATH timeout {UNANSWERED_SECONDS} orbyt-update"
            " >/dev/null 2>&1 || true",
            timeout=2 * UNANSWERED_SECONDS,
        )
        assert router.returncode(f"test -e {COPY}") == 0
    finally:
        router.run(f"rm -rf {directory} {COPY}")


def _settled(router: Router) -> JSONObject | None:
    """Return the releases' page once no sync runs.

    None while one does.
    """
    shown = page_answer(router, LUCI_ORBYT, "releases")
    return None if shown["syncing"] else shown


@spec(CAPABILITY, "The local repository in the web interface", "The releases' page")
def test_the_releases_page_shows_the_local_repository(
    repository: Releases, board: Board
) -> None:
    router = repository.router
    current = repository.synced()
    shown = page_answer(router, LUCI_ORBYT, "releases")
    assert (shown["mounted"], shown["current"]) == (True, current)
    assert sorted(release["tag"] for release in shown["releases"]) == sorted(
        repository.kept()
    )
    assert shown["device"] == board.device
    assert shown["channel"] == "stable"
    assert shown["system"]["name"]


@spec(CAPABILITY, "The local repository in the web interface", "Sync from the page")
def test_a_sync_from_the_page(repository: Releases) -> None:
    router = repository.router
    repository.synced()
    tag = repository.publish()
    assert page_answer(router, LUCI_ORBYT, "release_sync") == {"ok": True}
    until(
        lambda: repository.current() == tag,
        timeout=sync.TIMEOUT,
        what=f"{tag} current",
    )
    shown = until(lambda: _settled(router), timeout=60, what="the sync ended")
    assert shown["current"] == tag
    # A sync since the boot, which the page knows by the sync's lock:
    # the log's lines of it roll away.
    assert shown["synced"]
    assert any(f"{tag} is current" in line for line in shown["log"]), shown["log"]


@spec(CAPABILITY, "The local repository in the web interface", "An upgrade that runs")
def test_an_upgrade_runs_alone(repository: Releases) -> None:
    router = repository.router
    repository.synced()
    router.run(f"mkfifo {UPGRADE_HELD}")
    router.detach(UPGRADES)
    try:
        until(
            lambda: page_answer(router, LUCI_ORBYT, "releases")["upgrading"],
            timeout=LOCK_TIMEOUT,
            what="an upgrade on the page",
        )
        for operation in ("release_sync", "release_upgrade"):
            answer = page_answer(router, LUCI_ORBYT, operation)
            assert answer == {"error": "upgrading"}, (operation, answer)
        # The command refuses it as well, whoever asks.
        said = router.run("orbyt-update 2>&1; echo status=$?")
        assert "another upgrade runs" in said, said
        assert said.endswith("status=1"), said
    finally:
        router.run(f"timeout 10 sh -c 'echo >{UPGRADE_HELD}'; rm {UPGRADE_HELD}")


@spec(CAPABILITY, "A sync every day", "The sync's time across an upgrade")
def test_the_daily_sync_keeps_its_time(repository: Releases) -> None:
    router = repository.router
    saved = router.run(f"cat {CRONTAB}")
    logged = MOVED.partition(" /")[2]
    try:
        # The image's own line logs what the sync says; one moved to
        # another time is the only one after a new slot's first boot.
        assert router.run(f"grep -c '/{logged}$' {CRONTAB}") == "1"
        router.run(f"sed -i '/orbyt-sync/d' {CRONTAB} && echo '{MOVED}' >>{CRONTAB}")
        router.run(f"sh {SYNC_DEFAULTS}")
        lines = router.run(f"grep orbyt-sync {CRONTAB}").splitlines()
        assert lines == [MOVED], lines
    finally:
        router.run(f"cat > {CRONTAB} <<'EOF'\n{saved}\nEOF")


@spec(CAPABILITY, "The local repository in the web interface", "Upgrade from the page")
def test_an_upgrade_from_the_page(repository: Releases) -> None:
    """The module's last test: an upgrade keeps no trust in the CA."""
    router = repository.router
    repository.synced()
    running = slot(router)
    previous_boot = router.boot_id()
    assert page_answer(router, LUCI_ORBYT, "release_upgrade", {"keep": True}) == {
        "ok": True
    }
    router.wait_rebooted(previous_boot, timeout=UPGRADE_TIMEOUT)
    repository.online.reconnected()
    wait_mounted(router)
    assert slot(router) == other(running)
    # Confirmed after its trial: the upgrade booted it on trial.
    wait_confirmed(router, other(running))
