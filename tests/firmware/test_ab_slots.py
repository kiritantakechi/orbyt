"""firmware/ab-slots: what a new slot starts with, and the switch.

An upgrade hands the configuration on to the other slot and nothing
else, and one switches between the slots by hand, with orbyt-slot or on
the web interface's page. How an upgrade writes the slot is
test_ab_upgrade.py's.
"""

from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.ab import FW_ENV, other, setenv, slot, wait_confirmed
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.image import DEFAULT_HOSTNAME

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.router import Router

CAPABILITY = "firmware/ab-slots"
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
# A trial's boot count, as the slots' page reads it.
TRIAL_BOOT = 2
# Where a test puts fw_printenv's configuration aside: without it, the
# environment cannot be read.
FW_ENV_ASIDE = scratch("fw_env.config")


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


@spec(CAPABILITY, "Manual slot switch", "Manually roll back to the previous version")
def test_manual_switch_back_to_slot_a(router: Router, upgrade_image: Path) -> None:
    router.upgrade(upgrade_image)
    wait_confirmed(router, "b")
    previous_boot = router.boot_id()
    router.detach("orbyt-slot switch")
    router.wait_rebooted(previous_boot)
    assert slot(router) == "a"
    wait_confirmed(router, "a")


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
    wait_confirmed(router, "b")
    previous_boot = router.boot_id()
    assert page_answer(router, LUCI_ORBYT, "slot_switch") == {"ok": True}
    router.wait_rebooted(previous_boot)
    assert slot(router) == "a"
    # Confirmed after its trial: the switch made it the trial slot.
    wait_confirmed(router, "a")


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
