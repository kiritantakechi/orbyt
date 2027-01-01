"""orbyt-peer-relay: the firewall rule of tailscaled's Peer Relay.

The program runs on a stand-in for the router, whose tailscaled says on
which port its relay listens and whose ubus notes what procd is told
(orbyt_tests.model.fake_tailscale).
"""

import json
import subprocess
from contextlib import contextmanager
from typing import TYPE_CHECKING

from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.model.fake_tailscale import Router, Tailscaled

SERVICE = "orbyt-peer-relay"
PROGRAM = f"usr/libexec/{SERVICE}"
TOLD = "ubus/service.set_data.called"


def _rules(port: int) -> JSONObject:
    """Return the service data that has the WAN accept ``port``."""
    rule = {"type": "rule", "src": "wan", "proto": "udp", "dest_port": str(port)}
    return {"firewall": [{**rule, "target": "ACCEPT"}]}


@contextmanager
def _following(router: Router) -> Generator[None]:
    """Have the program run and ask often, for the context."""
    text = router.read(PROGRAM)
    router.write(PROGRAM, text.replace("INTERVAL = 5000", "INTERVAL = 20"))
    with subprocess.Popen([router.root / PROGRAM], env=router.environment) as program:
        try:
            yield
        finally:
            program.terminate()


def _wait_told(router: Router, data: JSONObject, what: str) -> None:
    """Wait until procd has ``data`` for the service."""
    path = router.root / TOLD
    until(path.exists, what="word to procd", timeout=30, every=0.02)
    said = {"name": SERVICE, "data": data}
    until(
        lambda: json.loads(router.read(TOLD)) == said,
        what=what,
        timeout=30,
        every=0.02,
    )


def test_the_wan_accepts_the_port_that_the_relay_listens_on(
    router: Router, tailscaled: Tailscaled
) -> None:
    with _following(router):
        _wait_told(router, {}, "nothing for a relay that is off")
        tailscaled.relay_port = 41642
        _wait_told(router, _rules(41642), "the relay's port")
        tailscaled.relay_port = 41643
        _wait_told(router, _rules(41643), "the relay's new port")
        # tailscaled picked it at random.
        tailscaled.relay_port = 0
        _wait_told(router, {}, "nothing for a random port")
        tailscaled.relay_port = 41642
        _wait_told(router, _rules(41642), "the relay's port again")
        tailscaled.shutdown()
        tailscaled.server_close()
        _wait_told(router, {}, "nothing without a tailscaled")


def test_a_port_that_procd_does_not_take_ends_the_program(router: Router) -> None:
    router.write("ubus/error", "Permission denied")
    result = router.result(PROGRAM)
    assert result.returncode != 0
    assert "procd did not take the port: Permission denied" in result.stderr
