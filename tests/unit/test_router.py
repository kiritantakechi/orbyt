"""What the router's harness reads and writes over its shell.

(orbyt_tests.device.router)

procd's list of a service's instances, a uci batch with its commits, a
file's mode and owner, and the end of the system log, each from a shell
that answers with a set text.
"""

import json

import pytest

from orbyt_tests.device.paths import ROOT_ALONE
from orbyt_tests.device.router import Instance, Router

# What procd lists of a service with one instance that runs, started
# again twice, and one that has ended.
LISTED = {
    "ttyd": {
        "instances": {
            "ttyd.ttyd": {
                "running": True,
                "pid": 4711,
                "command": ["/usr/bin/ttyd", "-i", "br-lan", "/bin/login"],
                "term_timeout": 5,
                "respawn_count": 2,
            },
            "ttyd.tls": {
                "running": False,
                "command": ["/usr/bin/ttyd", "-p", "7682", "/bin/login"],
                "term_timeout": 5,
                "exit_code": 1,
            },
        }
    }
}


def _router(monkeypatch: pytest.MonkeyPatch, answer: str) -> tuple[Router, list[str]]:
    """Return a router whose shell answers ``answer``, and its commands.

    The list takes each command the router is given.
    """
    router = Router.__new__(Router)
    commands: list[str] = []

    def run(command: str) -> str:
        commands.append(command)
        return answer

    monkeypatch.setattr(router, "run", run)
    return router, commands


def test_instances_are_procd_s_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    router, commands = _router(monkeypatch, json.dumps(LISTED))
    assert router.instances("ttyd") == {
        "ttyd.ttyd": Instance(
            pid=4711,
            command=("/usr/bin/ttyd", "-i", "br-lan", "/bin/login"),
            respawns=2,
        ),
        "ttyd.tls": Instance(
            pid=None, command=("/usr/bin/ttyd", "-p", "7682", "/bin/login"), respawns=0
        ),
    }
    assert commands == ['ubus call service list \'{"name": "ttyd"}\'']


def test_only_a_running_instance_has_a_process(monkeypatch: pytest.MonkeyPatch) -> None:
    router, _ = _router(monkeypatch, json.dumps(LISTED))
    assert router.pids("ttyd") == {"ttyd.ttyd": 4711}


@pytest.mark.parametrize("listed", [{}, {"ttyd": {}}, {"ttyd": {"instances": {}}}])
def test_a_service_procd_does_not_run_has_no_instance(
    monkeypatch: pytest.MonkeyPatch, listed: dict[str, object]
) -> None:
    router, _ = _router(monkeypatch, json.dumps(listed))
    assert router.instances("ttyd") == {}
    assert router.pids("ttyd") == {}


def test_a_batch_is_committed_to_each_package(monkeypatch: pytest.MonkeyPatch) -> None:
    router, commands = _router(monkeypatch, "")
    router.uci("set uhttpd.main.cert='c'\nset dhcp.router=domain", "uhttpd", "dhcp")
    applied = (
        "uci -q batch <<'EOF'\n"
        "set uhttpd.main.cert='c'\nset dhcp.router=domain\n"
        "EOF\n"
        "uci commit uhttpd && uci commit dhcp"
    )
    assert commands == [applied]


def test_a_file_s_mode_owner_and_group_are_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line = "-rw-------    1 0        0              612 Nov 30 10:00 /etc/config/ddns"
    router, commands = _router(monkeypatch, line)
    assert router.listed("/etc/config/ddns") == ROOT_ALONE
    assert commands == ["ls -ln /etc/config/ddns"]


def test_the_log_s_end_is_one_sender_s(monkeypatch: pytest.MonkeyPatch) -> None:
    router, commands = _router(monkeypatch, "a line")
    assert router.log("acme") == "a line"
    assert router.log("orbyt-containers", lines=5) == "a line"
    assert commands == [
        "logread -e acme | tail -n 20",
        "logread -e orbyt-containers | tail -n 5",
    ]
