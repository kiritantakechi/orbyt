"""services/certificates: the router's certificate from an ACME CA.

The module's router holds the certificate the config push's template
describes, written as the push writes it, issued by Pebble on the
emulated internet over the DNS-01 challenge at the stand-in for
Cloudflare, with the web server configured for it beforehand. Each test
leaves the certificate issued and served.
"""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.arguments import recorded
from orbyt_tests.device.clock import set_clock
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import acme, cloudflare
from orbyt_tests.services import certs, ddns
from orbyt_tests.services.certs import Certs

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.services.datapath import Online

CAPABILITY = "services/certificates"
# The package's own configuration and the image's defaults for it, as
# the first boot finds them.
PACKAGED = f"/rom{certs.CONFIG}"
DEFAULTS = "/rom/etc/uci-defaults/94-orbyt-acme"
CERTIFICATES = "uci -q show acme | sed -n 's/^acme\\.\\([^.=]*\\)=cert$/\\1/p'"
WEB_PORTS = (80, 443)
CURL = "/usr/bin/curl"
CURL_ARGUMENTS = scratch("acme-curl-arguments")
# Every process's command line, one a line.
COMMANDS = (
    "for cmdline in /proc/[0-9]*/cmdline; do tr '\\0' ' ' <$cmdline; echo; done"
    " 2>/dev/null"
)
MENU = "/usr/share/luci/menu.d/luci-app-acme.json"
# The time acme.sh will renew at, as it recorded it.
RENEWAL_TIME = (
    "sed -n \"s/^Le_NextRenewTime='\\([0-9]*\\)'$/\\1/p\" " + certs.STATE_CONFIG
)


@pytest.fixture(scope="module")
def certificate(trusted_ca: Online) -> Iterator[Certs]:
    """Configure the web server, then the certificate, and await it.

    A LAN client is then served the certificate by its name.
    """
    router, network = trusted_ca.router, trusted_ca.network
    root = network.layout.cloudflare
    preset = tuple(router.run(CERTIFICATES).split())
    cloudflare.write(root, ddns.account())
    cloudflare.forget(root)
    # The web server and the LAN's record first, as a push applies its
    # templates in one go and the issuance takes its time.
    record = certs.lan_record(router.address)
    certs.apply(router, "\n".join((*certs.WEB_SERVER, *record)), "uhttpd", "dhcp")
    router.run("reload_config")
    unissued = Certs(trusted_ca, root, acme.root(network), preset, (0, {}))
    until(
        lambda: router.returncode(f"[ -s {certs.FULLCHAIN} ]") == 0,
        timeout=certs.SERVE_TIMEOUT,
        what="web server reloaded on its new configuration",
    )
    before = (unissued.http(), unissued.served())
    certs.apply(router, certs.batch(ddns.TOKEN), "acme")
    router.run("reload_config")
    held = Certs(trusted_ca, root, unissued.authority, preset, before)
    held.wait_issued()
    held.wait_served()
    yield held
    cloudflare.forget(root)


@spec(CAPABILITY, "No certificate until configured", "A fresh install")
def test_a_fresh_install_has_no_certificate(certificate: Certs) -> None:
    assert certificate.preset == ()


@spec(
    CAPABILITY,
    "No certificate until configured",
    "An upgrade that brings certificates",
)
def test_an_upgrade_leaves_no_example(certificate: Certs) -> None:
    router = certificate.router
    saved = scratch("acme-saved")
    router.run(f"cp -p {certs.CONFIG} {saved}")
    try:
        # The first image with certificates: the package's file as it
        # ships it, examples and all, and the defaults run over it.
        router.run(f"cp -p {PACKAGED} {certs.CONFIG}")
        assert router.run(CERTIFICATES).split() == [
            "example_wildcard",
            "example_subdomain",
        ]
        router.run(f"sh {DEFAULTS}")
        assert router.run(CERTIFICATES).split() == []
        # A certificate the operator made of an example is theirs.
        router.run(
            f"cp -p {PACKAGED} {certs.CONFIG}"
            " && uci delete acme.example_wildcard.domains"
            f" && uci add_list acme.example_wildcard.domains={certs.NAME}"
            f" && uci commit acme && sh {DEFAULTS}"
        )
        assert router.run(CERTIFICATES).split() == ["example_wildcard"]
    finally:
        router.run(f"cp -p {saved} {certs.CONFIG}")


@spec(CAPABILITY, "The web interface over HTTPS", "Before the certificate is issued")
def test_the_web_interface_answers_before_the_certificate(certificate: Certs) -> None:
    status, secured = certificate.before
    assert status in certs.ANSWERS
    # Over HTTPS, whatever answered then had no certificate of the CA's.
    assert secured["verified"] is False


@spec(CAPABILITY, "A certificate by DNS-01 at Cloudflare", "Issued once configured")
def test_the_certificate_is_issued_for_the_name(certificate: Certs) -> None:
    router, root = certificate.router, certificate.root
    shown = router.run(
        f"openssl x509 -in {certs.FULLCHAIN} -noout -issuer -ext subjectAltName"
    )
    assert "Pebble" in shown
    assert f"DNS:{certs.NAME}" in shown
    # The key is the certificate's, and root's alone.
    assert router.run(
        f"openssl x509 -in {certs.FULLCHAIN} -noout -pubkey"
    ) == router.run(f"openssl pkey -in {certs.KEY} -pubout")
    assert router.run(f"ls -lnL {certs.KEY}").split()[0] == "-rw-------"
    # Nothing of the web server answers the internet, for the challenge
    # or after it.
    for port in WEB_PORTS:
        answer = certificate.online.network["inet"].probe(
            "connect", certificate.online.wan_address, "--port", str(port)
        )
        assert answer == {"connection": "refused"}, port
    # The challenge's record came and went.
    methods = [request.method for request in cloudflare.requests(root)]
    assert "POST" in methods
    assert "DELETE" in methods
    assert cloudflare.records(cloudflare.account(root), certs.CHALLENGE, "TXT") == ()


@spec(CAPABILITY, "The web interface over HTTPS", "Served once issued")
def test_a_lan_client_is_served_the_certificate(certificate: Certs) -> None:
    client = certificate.online.client()
    resolved = client.probe(
        "resolve", certs.NAME, "--server", certificate.router.address
    )
    assert resolved["answers"] == [certificate.router.address]
    seen = certificate.served()
    assert seen["verified"] is True, seen
    assert seen["names"] == [certs.NAME]
    assert seen["status"] in certs.ANSWERS
    assert certificate.http() in certs.ANSWERS


@spec(CAPABILITY, "Renewed when due", "A certificate not yet due")
def test_a_check_with_nothing_due_orders_nothing(certificate: Certs) -> None:
    router, root = certificate.router, certificate.root
    before = certs.serial(router)
    cloudflare.forget(root)
    certificate.run()
    assert cloudflare.requests(root) == []
    assert certs.serial(router) == before


@spec(CAPABILITY, "Renewed when due", "A certificate due for renewal")
def test_a_certificate_due_is_renewed_and_served(certificate: Certs) -> None:
    router = certificate.router
    before = certs.serial(router)
    due = int(router.run(RENEWAL_TIME))
    try:
        # An hour past the time acme.sh took from the CA's renewal
        # information.
        router.run(f"date -s @{due + 3600} >/dev/null")
        certificate.run()
        renewed = certs.serial(router)
        assert renewed != before
        certificate.wait_served(renewed)
    finally:
        set_clock(router)


@spec(CAPABILITY, "The API token kept secret", "Readable by root alone")
def test_the_token_s_files_are_root_s_alone(certificate: Certs) -> None:
    router = certificate.router
    holding = router.run(f"grep -rlF {ddns.TOKEN} /etc").split()
    # The configuration, and the account acme.sh keeps the token in.
    assert certs.CONFIG in holding
    assert len(holding) > 1
    for file in holding:
        mode, _, owner, group = router.run(f"ls -ln {file}").split()[:4]
        assert (mode, owner, group) == ("-rw-------", "0", "0"), file


def _issue_anew(certificate: Certs) -> None:
    """Start an issuance from nothing, as the first one was."""
    router = certificate.router
    assert not certs.running(router)
    router.run(f"rm -rf {certs.STATE} && {certs.RENEW} >/dev/null")


@spec(CAPABILITY, "The API token kept secret", "No process's arguments")
def test_the_token_is_in_no_process_s_arguments(certificate: Certs) -> None:
    router, root = certificate.router, certificate.root
    router.run(f"rm -f {CURL_ARGUMENTS}")
    cloudflare.forget(root)
    try:
        with recorded(router, CURL, CURL_ARGUMENTS):
            with cloudflare.held(root):
                _issue_anew(certificate)
                until(
                    lambda: cloudflare.requests(root),
                    timeout=certs.ISSUE_TIMEOUT,
                    what="held request at the stand-in",
                )
                # The request waits for its answer: curl runs.
                commands = router.run(COMMANDS)
            certificate.wait_issued()
    finally:
        certificate.wait_issued()
        certificate.wait_served()
    asked = cloudflare.requests(root)
    assert {request.token for request in asked} == {ddns.TOKEN}
    # While the request waited, curl ran, the token not on its line.
    assert "curl" in commands
    assert ddns.TOKEN not in commands
    # Every run of curl took its headers from a file, and none the
    # token.
    curl = router.run(f"cat {CURL_ARGUMENTS}")
    assert "-H @" in curl
    assert ddns.TOKEN not in curl


@spec(CAPABILITY, "The API token kept secret", "Not in the logs")
def test_the_token_is_in_no_log(certificate: Certs) -> None:
    router = certificate.router
    router.run("uci set acme.@acme[0].debug=1 && uci commit acme")
    try:
        _issue_anew(certificate)
        certificate.wait_issued()
    finally:
        router.run("uci set acme.@acme[0].debug=0 && uci commit acme")
        certificate.wait_issued()
        certificate.wait_served()
    logs = router.run("logread")
    # The run's debugging was logged, its requests to Cloudflare too.
    assert "_CURL=" in logs
    assert "api.cloudflare.com" in logs
    assert ddns.TOKEN not in logs


@spec(CAPABILITY, "Certificates in the web interface", "The issued certificates")
def test_the_page_s_backend_lists_the_certificate(certificate: Certs) -> None:
    router = certificate.router
    assert '"admin/services/acme"' in router.run(f"cat {MENU}")
    listed = router.run(f'ubus call file list \'{{"path":"{certs.LINKS}"}}\'')
    assert f"{certs.NAME}.fullchain.crt" in listed
