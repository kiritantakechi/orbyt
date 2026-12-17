"""services/dynamic-dns: the WAN's addresses in DNS at Cloudflare.

The module's router runs the two services the config push's template
holds, written as the push writes them, against the stand-in for
Cloudflare's API on the emulated internet. Each test leaves both records
on the WAN's addresses and the services on the module's token.
"""

import json
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.arguments import command_lines, recorded
from orbyt_tests.device.paths import ROOT_ALONE, scratch
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare
from orbyt_tests.services import ddns
from orbyt_tests.services.ddns import DDNS

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.device.router import Router
    from orbyt_tests.services.datapath import Online

CAPABILITY = "services/dynamic-dns"
# The package's own configuration and the image's defaults for it, as
# the first boot finds them.
PACKAGED = f"/rom{ddns.CONFIG}"
DEFAULTS = "/rom/etc/uci-defaults/93-orbyt-ddns"
SERVICES = "uci -q show ddns | sed -n 's/^ddns\\.\\([^.=]*\\)=service$/\\1/p'"
# BusyBox's awk and sed, which the updater's functions run.
AWK = "/usr/bin/awk"
SED = "/bin/sed"
AWK_ARGUMENTS = scratch("ddns-awk-arguments")
SED_ARGUMENTS = scratch("ddns-sed-arguments")
# The package's script for the interfaces' hotplug events.
HOTPLUG = "/etc/hotplug.d/iface/95-ddns"
MENU = "/usr/share/luci/menu.d/luci-app-ddns.json"
# LuCI's Simplified Chinese catalogue of the page.
CATALOGUE = "/usr/lib/lua/luci/i18n/ddns.zh-cn.lmo"


@pytest.fixture(scope="module")
def services(trusted_ca: Online) -> Iterator[DDNS]:
    """Run the two services against the stand-in's account.

    Both records then hold the WAN's addresses.
    """
    router = trusted_ca.router
    root = trusted_ca.network.layout.cloudflare
    preset = tuple(router.run(SERVICES).split())
    cloudflare.write(root, ddns.account())
    cloudflare.forget(root)
    router.uci(ddns.batch(ddns.TOKEN), ddns.SERVICE)
    router.run("reload_config")
    running = DDNS(trusted_ca, root, preset)
    running.wait_current()
    yield running
    cloudflare.forget(root)


@spec(CAPABILITY, "No service until configured", "A fresh install")
def test_a_fresh_install_has_no_service(services: DDNS) -> None:
    assert services.preset == ()


@spec(CAPABILITY, "No service until configured", "An upgrade that brings dynamic DNS")
def test_an_upgrade_leaves_no_example(services: DDNS) -> None:
    router = services.router
    saved = scratch("ddns-saved")
    router.run(f"cp -p {ddns.CONFIG} {saved}")
    try:
        # The first image with dynamic DNS: the package's file as it
        # ships it, examples and all, and the defaults run over it.
        router.run(f"cp -p {PACKAGED} {ddns.CONFIG}")
        assert router.run(SERVICES).split() == ["myddns_ipv4", "myddns_ipv6"]
        router.run(f"sh {DEFAULTS}")
        assert router.run(SERVICES).split() == []
        # A service the operator made of an example is theirs.
        router.run(
            f"cp -p {PACKAGED} {ddns.CONFIG}"
            " && uci set ddns.myddns_ipv4.username=operator && uci commit ddns"
            f" && sh {DEFAULTS}"
        )
        assert router.run(SERVICES).split() == ["myddns_ipv4"]
    finally:
        router.run(f"cp -p {saved} {ddns.CONFIG}")


@spec(CAPABILITY, "The WAN's addresses in DNS", "Records after dialing in")
def test_both_records_hold_the_wan_s_addresses(services: DDNS) -> None:
    assert services.is_current()
    assert set(ddns.updaters(services.router)) == set(ddns.SERVICES)


@spec(CAPABILITY, "Updates when the address changes", "A new address after a redial")
def test_a_redial_s_address_reaches_the_record(services: DDNS) -> None:
    before = services.online.wan_address
    services.online.redial()
    after = services.online.wan_address
    assert after != before
    until(
        lambda: cloudflare.content(services.root, ddns.HOST, "A") == after,
        timeout=ddns.UPDATE_TIMEOUT,
        what=f"A record on the new address {after}",
        notes=services.notes,
    )
    services.wait_current()
    assert "wan6" in ddns.updaters(services.router)


@spec(CAPABILITY, "Updates when the address changes", "A record already current")
def test_a_current_record_is_read_and_not_written(services: DDNS) -> None:
    services.restart()
    services.wait_settled()
    asked = cloudflare.requests(services.root)
    assert {request.method for request in asked} == {"GET"}, asked
    # Each service read its own record.
    for kind in ddns.SERVICES.values():
        assert any(f"type={kind}" in request.path for request in asked), kind


@spec(
    CAPABILITY, "Updates when the address changes", "An ifup with no ifdown before it"
)
def test_an_ifup_alone_has_the_record_checked(services: DDNS) -> None:
    router, root = services.router, services.root
    services.wait_settled()
    before = ddns.updaters(router)
    # As after a redial whose ifdown netifd dropped for the ifup behind
    # it (an interface has one pending event): the record is on another
    # address than the WAN's, and the updater waits for its next check.
    cloudflare.set_content(root, ddns.HOST, "A", ddns.STALE["A"])
    try:
        router.run(f"ACTION=ifup INTERFACE=wan sh {HOTPLUG}")
        until(
            lambda: cloudflare.content(root, ddns.HOST, "A") != ddns.STALE["A"],
            timeout=ddns.UPDATE_TIMEOUT,
            what="A record written after the ifup",
            notes=services.notes,
        )
        after = ddns.updaters(router)
        assert after["wan4"] != before["wan4"]
        # The event was the WAN's: the other service's updater ran on.
        assert after["wan6"] == before["wan6"]
    finally:
        services.restart()
        services.wait_current()
        services.wait_settled()


@spec(CAPABILITY, "The API token kept secret", "Readable by root alone")
def test_the_token_s_file_is_root_s_alone(services: DDNS) -> None:
    assert services.router.listed(ddns.CONFIG) == ROOT_ALONE
    assert ddns.TOKEN in services.router.run(f"cat {ddns.CONFIG}")


@spec(CAPABILITY, "The API token kept secret", "No process's arguments")
def test_the_token_is_in_no_process_s_arguments(services: DDNS) -> None:
    router, root = services.router, services.root
    router.run(f"rm -f {AWK_ARGUMENTS} {SED_ARGUMENTS}")
    # An update is due: the A record holds another address.
    cloudflare.set_content(root, ddns.HOST, "A", ddns.STALE["A"])
    try:
        with recorded(router, AWK, AWK_ARGUMENTS), recorded(router, SED, SED_ARGUMENTS):
            with cloudflare.held(root):
                services.restart()
                until(
                    lambda: cloudflare.requests(root),
                    timeout=ddns.UPDATE_TIMEOUT,
                    what="held request at the stand-in",
                )
                # The request waits for its answer: curl runs.
                commands = command_lines(router)
            services.wait_current()
            services.wait_settled()
    finally:
        services.wait_current()
    asked = cloudflare.requests(root)
    assert {request.token for request in asked} == {ddns.TOKEN}
    assert "PATCH" in {request.method for request in asked}
    # The updater's functions ran awk and sed all the while, for the
    # password's encoding and for each line of the log.
    awk, sed = (router.run(f"cat {file}") for file in (AWK_ARGUMENTS, SED_ARGUMENTS))
    assert awk
    assert ddns.TOKEN not in awk
    assert ddns.TOKEN not in sed
    # While the request waited, curl ran, the token not on its line.
    assert "curl" in commands
    assert ddns.TOKEN not in commands


@spec(CAPABILITY, "The API token kept secret", "Not in the logs")
def test_the_token_is_in_no_log(services: DDNS) -> None:
    router, root = services.router, services.root
    # An update at the log's most detailed: the file takes every level,
    # the section's options and each command among them.
    cloudflare.set_content(root, ddns.HOST, "AAAA", ddns.STALE["AAAA"])
    try:
        services.restart()
    finally:
        services.wait_current()
    services.wait_settled()
    logs = router.run(f"cat {ddns.LOGS}/wan4.log {ddns.LOGS}/wan6.log")
    # The options were logged, the password masked among them.
    assert "password=" in logs
    assert ddns.TOKEN not in logs
    assert ddns.TOKEN not in router.run("logread")


@spec(CAPABILITY, "A changed configuration takes effect", "A new token")
def test_a_new_token_is_used_after_a_reload(services: DDNS) -> None:
    router, root = services.router, services.root

    def write(token: str) -> None:
        """Make ``token`` the account's and the services'."""
        cloudflare.set_token(root, token)
        router.uci(
            "\n".join(f"set ddns.{name}.password='{token}'" for name in ddns.SERVICES),
            ddns.SERVICE,
        )

    try:
        write(ddns.OTHER_TOKEN)
        cloudflare.forget(root)
        router.run("reload_config")
        until(
            lambda: (
                {request.token for request in cloudflare.requests(root)}
                == {ddns.OTHER_TOKEN}
            ),
            timeout=60,
            what="request with the new token",
            notes=lambda: [f"asked: {cloudflare.requests(root)}"],
        )
    finally:
        # Back on the module's token, whatever the reload did.
        write(ddns.TOKEN)
        services.restart()
        services.wait_current()
        services.wait_settled()


@spec(CAPABILITY, "Dynamic DNS in the web interface", "The services' state")
def test_the_page_s_backend_lists_the_services(services: DDNS) -> None:
    router: Router = services.router
    assert "admin/services/ddns" in json.loads(router.run(f"cat {MENU}"))
    assert router.returncode(f"[ -s {CATALOGUE} ]") == 0
    addresses = ddns.wan_addresses(services.online)

    def is_listed() -> bool:
        state = ddns.status(router)
        return set(state) == set(ddns.SERVICES) and all(
            isinstance(state[name].get("pid"), int)
            and ddns.is_same(str(state[name].get("ip")), addresses[kind])
            for name, kind in ddns.SERVICES.items()
        )

    until(
        is_listed,
        timeout=ddns.UPDATE_TIMEOUT,
        what="services listed with their records' addresses",
        notes=lambda: [f"status: {ddns.status(router)}"],
    )
