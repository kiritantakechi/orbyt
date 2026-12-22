"""firmware/ab-upgrade: an upgrade writes the other slot and tries it.

The upgrade hands the configuration on to the other slot.
"""

import tarfile
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.ab import (
    FW_ENV,
    boot_area_sha256,
    erofs_size,
    getenv,
    other,
    partition,
    setenv,
    slot,
    slot_sha256,
)
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.paths import UPGRADE_IMAGE, scratch
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.image import (
    DEFAULT_HOSTNAME,
    SLOT_PARTITIONS,
    gunzip_first_member,
)
from orbyt_tests.model.poll import holds

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.boards import Board

CAPABILITY = "firmware/ab-upgrade"
# Slow enough that a power cut lands in the middle of writing a slot.
THROTTLED_WRITE = 2 << 20
HOSTNAME = "upgraded"
# What the image's defaults configure (uci-defaults 90-orbyt-defaults),
# and an administrator's changes to it: options set anew, sections
# removed, and an example's name taken for a service of their own. The
# certificate names its validation, which acme-common's own script adds
# at a slot's first boot to one that does not.
DEFAULTS = (
    "system",
    "network",
    "firewall",
    "dhcp",
    "qosify",
    "upnpd",
    "ksmbd",
    "nlbwmon",
    "ddns",
    "acme",
    "prometheus-node-exporter-ucode",
)
CHANGES = f"""set system.@system[0].hostname='{HOSTNAME}'
set network.wg0.listen_port='51821'
delete firewall.lan_podman
set dhcp.@dnsmasq[0].domain='home.arpa'
set qosify.wan.host_isolate='0'
delete upnpd.@perm_rule[0]
set ksmbd.shares.name='files'
set nlbwmon.@nlbwmon[0].commit_interval='12h'
set ddns.myddns_ipv4=service
set ddns.myddns_ipv4.enabled='0'
set acme.example_wildcard=cert
set acme.example_wildcard.enabled='0'
set acme.example_wildcard.validation_method='webroot'
delete prometheus-node-exporter-ucode.main.listen_interface"""
CONFIGURATION = " && ".join(f"uci export {package}" for package in DEFAULTS)
# An image whose every read waits: a FIFO, whose opening waits for a
# writer.
SLOW_IMAGE = scratch("slow-image")
VALIDATION = scratch("validation")
# How long the validation waits: longer than procd's watchdog timeout
# (30 s); and how long it may then take to end, the call's own limit.
SLOW_SECONDS = 45
VALIDATION_LIMIT = 300
# The upgrade hook, as sysupgrade's second stage loads it, in a shell of
# a test.
HOOK = ". /lib/functions.sh && include /lib/upgrade"
# An upgrade image cut short inside its root member, an uncompressed
# tar, and how long the router may take to unpack the image once: under
# TCG, on a slow runner, two passes over it took over 120 s.
BROKEN_IMAGE = scratch("broken-image.tar")
UNPACK_LIMIT = 300
BACKUP = scratch("backup.tgz")
# The A/B upgrade's file, renamed to be read first; an image for another
# device and the metadata it is given.
FIRST_FILE = "/lib/upgrade/0-orbyt-ab.sh"
OTHER_IMAGE = scratch("other-device.tar.gz")
# The upgrade image without its signature.
UNSIGNED_IMAGE = scratch("unsigned.tar.gz")
METADATA = scratch("meta.json")
# What the A/B switch writes, as it was before an upgrade.
SWITCH = ("boot_slot", "upgrade_available", "bootcount")
# How long the upgrade hook may take to write a slot.
WRITE_LIMIT = 600
# How long a trial boot may take until the health check confirms it.
CONFIRM_TIMEOUT = 400
# A trial's boot count, as the slots' page reads it.
TRIAL_BOOT = 2
# Where a test puts fw_printenv's configuration aside: without it, the
# environment cannot be read.
FW_ENV_ASIDE = scratch("fw_env.config")


def _switch(router: Router) -> tuple[str | None, ...]:
    """Return the A/B switch's variables from the U-Boot environment."""
    return tuple(getenv(router, name) for name in SWITCH)


def _confirmed(router: Router, which: str) -> None:
    """Wait until the health check confirms trial slot ``which``."""
    router.wait_logged(
        f"slot {which} passed its trial boot and is confirmed",
        by="orbyt-healthcheck",
        timeout=CONFIRM_TIMEOUT,
        every=2,
    )


@spec(CAPABILITY, "Write only the inactive slot", "Upgrade from slot A")
def test_upgrade_writes_only_slot_b(router: Router, upgrade_image: Path) -> None:
    before = (slot_sha256(router, "a"), boot_area_sha256(router))
    router.upgrade(upgrade_image)
    assert slot(router) == "b"
    assert (slot_sha256(router, "a"), boot_area_sha256(router)) == before


@spec(CAPABILITY, "Write only the inactive slot", "Upgrade during a trial boot")
def test_no_upgrade_while_the_running_slot_is_on_trial(
    router: Router, upgrade_image: Path
) -> None:
    running = slot(router)
    other = "b" if running == "a" else "a"
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=0)
    router.put(upgrade_image, UPGRADE_IMAGE)
    before = (slot_sha256(router, other), _switch(router))
    previous_boot = router.boot_id()
    output = router.run(f"sysupgrade {UPGRADE_IMAGE} 2>&1; echo exit=$?", timeout=120)
    assert f"Slot {running} is on trial" in output, output
    assert output.endswith("exit=1"), output
    assert router.boot_id() == previous_boot
    assert (slot_sha256(router, other), _switch(router)) == before


@spec(CAPABILITY, "Write only the inactive slot", "Power loss mid-upgrade")
def test_power_loss_keeps_slot_a(router: Router, upgrade_image: Path) -> None:
    emulator = router.emulator
    router.put(upgrade_image, UPGRADE_IMAGE)
    with emulator.throttled_writes(THROTTLED_WRITE):
        since = emulator.console.mark()
        router.detach(f"sysupgrade {UPGRADE_IMAGE}")
        emulator.console.wait_for("Writing slot b", since=since, timeout=300)
        router.disconnect()
        emulator.power_cut()
    emulator.power_on()
    router.wait_ready()
    assert slot(router) == "a"


@spec(
    CAPABILITY,
    "New slot starts with a fresh overlay",
    "Leftover file in the old overlay",
)
def test_new_slot_starts_fresh(router: Router, upgrade_image: Path) -> None:
    setenv(router, boot_slot="b")
    router.reboot()
    router.run("echo old > /root/leftover && sync")
    setenv(router, boot_slot="a")
    router.reboot()
    router.upgrade(upgrade_image)
    assert slot(router) == "b"
    assert router.returncode("[ -e /root/leftover ]") != 0


@spec(CAPABILITY, "Config migration", "Config-preserving upgrade")
def test_upgrade_keeps_the_configuration(router: Router, upgrade_image: Path) -> None:
    # The image's defaults apply to a fresh configuration alone: one the
    # upgrade carries over is the same after the new slot's first boot.
    router.uci(CHANGES, *DEFAULTS)
    before = router.run(CONFIGURATION)
    router.upgrade(upgrade_image)
    assert slot(router) == "b"
    assert router.run(CONFIGURATION) == before


@spec(CAPABILITY, "Config migration", "Upgrade without preserving config")
def test_upgrade_without_the_configuration(router: Router, upgrade_image: Path) -> None:
    router.run(f"uci set system.@system[0].hostname={HOSTNAME} && uci commit system")
    router.upgrade(upgrade_image, "-n")
    assert slot(router) == "b"
    assert router.run("uci get system.@system[0].hostname") == DEFAULT_HOSTNAME


@spec(CAPABILITY, "Trial boot after a successful write", "Reboot after upgrade")
def test_upgrade_boots_the_new_slot_on_trial(
    router: Router, upgrade_image: Path
) -> None:
    router.upgrade(upgrade_image)
    assert slot(router) == "b"
    _confirmed(router, "b")


@spec(
    CAPABILITY, "The running slot booted again after a failed write", "Write that fails"
)
def test_a_write_that_fails_keeps_the_running_slot(
    router: Router, upgrade_image: Path, tmp_path: Path
) -> None:
    running = slot(router)
    router.put(upgrade_image, UPGRADE_IMAGE)
    # The image unpacked and cut a tenth short, as it streams (/tmp is
    # memory): inside root, its last and largest member. BusyBox tar
    # reads an archive to its end whichever member it extracts, so every
    # member's read then fails, kernel's too, though its data came
    # whole: the write stops at the kernel. The host reads the image's
    # size and members, so that the router unpacks it once.
    unpacked = tmp_path / "image.tar"
    with upgrade_image.open("rb") as source, unpacked.open("wb") as target:
        gunzip_first_member(source, target)
    with tarfile.open(unpacked) as archive:
        (root,) = [name for name in archive.getnames() if name.endswith("/root")]
    cut = unpacked.stat().st_size * 9 // 10
    router.run(
        f"gzip -dc {UPGRADE_IMAGE} | head -c {cut} >{BROKEN_IMAGE}",
        timeout=UNPACK_LIMIT,
    )
    assert router.returncode(f"tar -xOf {BROKEN_IMAGE} {root} >/dev/null 2>&1") != 0
    # The overlay's place is the size the write reads back from the
    # slot: the image's where a slot starts with one, as the running
    # slot does, and a failure where it does not, which fails the write
    # before it clears anything. A size of nothing would clear the
    # slot's start.
    _, system = (partition(number) for number in SLOT_PARTITIONS[running])
    read_back = router.run(f"{HOOK} && orbyt_ab_erofs_size {system}")
    assert int(read_back.splitlines()[-1]) == erofs_size(router, system)
    assert router.returncode(f"{HOOK} && orbyt_ab_erofs_size {BROKEN_IMAGE}") != 0
    before = _switch(router)
    output = router.run(
        f"{HOOK} && platform_do_upgrade {BROKEN_IMAGE} 2>&1; echo exit=$?",
        timeout=WRITE_LIMIT,
    )
    assert output.endswith("exit=1"), output
    assert _switch(router) == before
    previous_boot = router.boot_id()
    router.reboot()
    assert router.boot_id() != previous_boot
    assert slot(router) == running


@spec(
    CAPABILITY,
    "Trial boot after a successful write",
    "Configuration in place before the switch",
)
def test_the_configuration_is_in_place_before_the_switch(
    router: Router, upgrade_image: Path
) -> None:
    router.put(upgrade_image, UPGRADE_IMAGE)
    router.run(f"sysupgrade -b {BACKUP}", timeout=120)
    # The switch, recorded instead of written: whether the new slot's
    # boot partition (the hook's orbyt_boot_dev) holds the backup when
    # it comes.
    record = (
        'orbyt_ab_setenv() { mount -o ro "/dev/${orbyt_boot_dev}" /mnt'
        " && if [ -f /mnt/sysupgrade.tgz ]; then echo switch=backup-present;"
        " else echo switch=backup-absent; fi; umount /mnt; }"
    )
    output = router.run(
        f"{HOOK} && {record} && UPGRADE_BACKUP={BACKUP} BACKUP_FILE=sysupgrade.tgz"
        f" platform_do_upgrade {UPGRADE_IMAGE} 2>&1; echo exit=$?",
        timeout=WRITE_LIMIT,
    )
    assert "switch=backup-present" in output, output
    assert output.endswith("exit=0"), output


@spec(CAPABILITY, "Reject mismatched images", "Image for another device")
def test_image_for_another_board_is_rejected(
    router: Router, board: Board, upgrade_image: Path
) -> None:
    router.put(upgrade_image, UPGRADE_IMAGE)
    # Rewrite the metadata so that the image names another supported
    # board only.
    other = next(other for other in load_all() if other.id != board.id)
    router.run(
        f"fwtool -q -t -i {METADATA} {UPGRADE_IMAGE}"
        f" && sed -i 's/{board.board_name}/{other.board_name}/' {METADATA}"
        f" && fwtool -I {METADATA} {UPGRADE_IMAGE}"
    )
    before = (slot_sha256(router, "a"), slot_sha256(router, "b"))
    previous_boot = router.boot_id()
    output = router.run(f"sysupgrade {UPGRADE_IMAGE} 2>&1; echo exit=$?", timeout=120)
    assert "not supported by this image" in output
    assert output.endswith("exit=1")
    assert router.boot_id() == previous_boot
    assert (slot_sha256(router, "a"), slot_sha256(router, "b")) == before


@spec(
    CAPABILITY,
    "The platform hands the upgrade to the A/B slots",
    "The A/B upgrade's file read first",
)
def test_the_upgrade_holds_whatever_its_file_is_named(
    router: Router, board: Board, upgrade_image: Path
) -> None:
    # The file that defines the A/B upgrade, found by what it defines,
    # renamed so that sysupgrade reads it before every other file.
    router.run(f'mv "$(grep -l "^orbyt_ab_dir()" /lib/upgrade/*.sh)" {FIRST_FILE}')
    router.put(upgrade_image, UPGRADE_IMAGE)
    other = next(other for other in load_all() if other.id != board.id)
    router.run(
        f"cp {UPGRADE_IMAGE} {OTHER_IMAGE}"
        f" && fwtool -q -t -i {METADATA} {OTHER_IMAGE}"
        f" && sed -i 's/{board.board_name}/{other.board_name}/' {METADATA}"
        f" && fwtool -I {METADATA} {OTHER_IMAGE}"
    )
    before = (slot_sha256(router, "a"), slot_sha256(router, "b"))
    refused = router.run(f"sysupgrade {OTHER_IMAGE} 2>&1; echo exit=$?", timeout=120)
    assert "not supported by this image" in refused
    assert refused.endswith("exit=1")
    assert (slot_sha256(router, "a"), slot_sha256(router, "b")) == before
    boot_area = boot_area_sha256(router)
    router.upgrade(upgrade_image)
    assert slot(router) == "b"
    assert (slot_sha256(router, "a"), boot_area_sha256(router)) == (
        before[0],
        boot_area,
    )


@spec(
    CAPABILITY,
    "No forcing past the image signature",
    "A forced upgrade with an unsigned image",
)
def test_a_forced_unsigned_image_is_refused(
    router: Router, upgrade_image: Path
) -> None:
    router.put(upgrade_image, UPGRADE_IMAGE)
    # The image as signing found it: its metadata, no signature.
    router.run(f"fwtool -q -T -s /dev/null {UPGRADE_IMAGE} >{UNSIGNED_IMAGE}")
    before = (slot_sha256(router, "a"), slot_sha256(router, "b"))
    previous_boot = router.boot_id()
    output = router.run(
        f"sysupgrade -F {UNSIGNED_IMAGE} 2>&1; echo exit=$?", timeout=120
    )
    assert "carries no valid signature" in output, output
    assert "Image check failed." in output, output
    assert output.endswith("exit=1"), output
    assert router.boot_id() == previous_boot
    assert (slot_sha256(router, "a"), slot_sha256(router, "b")) == before


@spec(CAPABILITY, "Manual slot switch", "Manually roll back to the previous version")
def test_manual_switch_back_to_slot_a(router: Router, upgrade_image: Path) -> None:
    router.upgrade(upgrade_image)
    _confirmed(router, "b")
    previous_boot = router.boot_id()
    router.detach("orbyt-slot switch")
    router.wait_rebooted(previous_boot)
    assert slot(router) == "a"
    _confirmed(router, "a")


def _status(router: Router) -> dict[str, str]:
    """Return what ``orbyt-slot status`` shows, by its lines' names."""
    lines = router.run("orbyt-slot status").splitlines()
    return dict(line.split(": ", 1) for line in lines)


@spec(CAPABILITY, "The slots in the web interface", "The slots' page")
def test_the_slots_page_shows_the_slot_status(router: Router) -> None:
    running = slot(router)
    setenv(router, boot_slot=running, upgrade_available=1, bootcount=TRIAL_BOOT)
    shown = page_answer(router, LUCI_ORBYT, "slots")
    status = _status(router)
    assert (shown["slot"], shown["other"]) == (status["slot"], other(running))
    assert shown["state"] == "trial"
    assert status["state"] == f"trial, boot {shown['boot']} of {shown['bootlimit']}"
    assert shown["boot"] == TRIAL_BOOT
    checked = shown["health"]
    if checked is None:
        assert status["health"] == "pending"
    else:
        failed = " ".join(checked["failed"])
        assert status["health"].startswith(f"{checked['result']} at "), status
        assert status["health"].endswith(f" (failed: {failed})" if failed else "")
    setenv(router, boot_slot=running, upgrade_available=0, bootcount=0)
    assert page_answer(router, LUCI_ORBYT, "slots")["state"] == "confirmed"
    assert _status(router)["state"] == "confirmed"


@spec(CAPABILITY, "The slots in the web interface", "Switch from the page")
def test_a_switch_from_the_page_boots_the_other_slot_on_trial(
    router: Router, upgrade_image: Path
) -> None:
    router.upgrade(upgrade_image)
    _confirmed(router, "b")
    previous_boot = router.boot_id()
    assert page_answer(router, LUCI_ORBYT, "slot_switch") == {"ok": True}
    router.wait_rebooted(previous_boot)
    assert slot(router) == "a"
    # Confirmed after its trial: the switch made it the trial slot.
    _confirmed(router, "a")


@spec(CAPABILITY, "The slots in the web interface", "No switch without the environment")
def test_no_switch_from_the_page_without_the_environment(router: Router) -> None:
    previous_boot = router.boot_id()
    router.run(f"mv {FW_ENV} {FW_ENV_ASIDE}")
    try:
        assert page_answer(router, LUCI_ORBYT, "slots")["state"] == "unknown"
        assert page_answer(router, LUCI_ORBYT, "slot_switch") == {"error": "unknown"}
        # Nothing started that would reboot; the pattern's brackets keep
        # it from matching the shell that runs it.
        assert router.returncode("pgrep -f '[o]rbyt-slot switch' >/dev/null") != 0
        # The command refuses it as well, before it writes anything.
        said = router.run("orbyt-slot switch 2>&1; echo status=$?")
        assert "the U-Boot environment cannot be read" in said, said
        assert said.endswith("status=1"), said
    finally:
        router.run(f"mv {FW_ENV_ASIDE} {FW_ENV}")
    assert router.boot_id() == previous_boot
    assert page_answer(router, LUCI_ORBYT, "slots")["state"] in {"confirmed", "trial"}


@spec(
    CAPABILITY,
    "The system stays responsive while it checks an image",
    "A validation slower than the watchdog",
)
def test_a_slow_validation_keeps_the_system_going(router: Router) -> None:
    emulator = router.emulator
    logged = len(emulator.logged())
    previous_boot = router.boot_id()
    router.run(f"mkfifo {SLOW_IMAGE}")
    request = f'{{"path": "{SLOW_IMAGE}"}}'
    router.detach(
        f"ubus -t {VALIDATION_LIMIT} call system validate_firmware_image '{request}'"
        f" > {VALIDATION} 2>&1;"
        f" echo exit=$? >> {VALIDATION}"
    )
    holds(
        lambda: router.returncode("ubus -t 10 call system board", timeout=30) == 0,
        what="procd answering",
        during=SLOW_SECONDS,
        every=5,
    )
    assert router.boot_id() == previous_boot
    assert "watchdog_perform_action" not in emulator.logged()[logged:]
    # Each check that waits on the image now ends. One that reads it
    # gets an empty image from a writer, which opens and closes the FIFO
    # again and again. One that holds it read-write never sees the end
    # of its input, being a writer itself (fwtool), so it fails: its
    # process ends.
    router.detach(f"while :; do : > {SLOW_IMAGE}; done")
    router.run(
        f"until grep -q '^exit=' {VALIDATION}; do for fd in /proc/[0-9]*/fd/*; do"
        f' [ "$(readlink "$fd")" = {SLOW_IMAGE} ] || continue; pid=${{fd#/proc/}};'
        " pid=${pid%%/*}; case $(sed -n 's/^flags:[[:space:]]*//p'"
        " /proc/$pid/fdinfo/${fd##*/})"
        ' in *2) kill "$pid";; esac; done 2>/dev/null; sleep 1; done',
        timeout=VALIDATION_LIMIT,
    )
    validation = router.run(f"cat {VALIDATION}")
    assert validation.endswith("exit=0")
    assert '"valid": false' in validation
