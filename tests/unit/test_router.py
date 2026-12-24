"""What the router's harness reads and writes over SSH and HTTP.

(orbyt_tests.device.router)

procd's list of a service's instances, a uci batch with its commits, a
file's mode and owner, the end of the system log, and the module
requests the kernel's loader's stand-in recorded, each from a shell that
answers with a set text; ubus calls as LuCI's pages make them, and
LuCI's login, from a ubus endpoint that answers with a set reply.
"""

import json
from http import HTTPStatus

import pytest

from orbyt_tests.device.modules import ASKER, ModuleRequest, marked, module_requests
from orbyt_tests.device.paths import ROOT_ALONE
from orbyt_tests.device.procd import Instance
from orbyt_tests.device.router import ACCESS_DENIED, Router
from orbyt_tests.model import process
from orbyt_tests.sandbox.netprobe.terminal import NULL_SESSION

# What procd lists of a service with one instance that runs, started
# again twice, and one that has ended and is not started again; and of
# a jailed service that a newer procd's policy starts again.
LISTED = frozendict(
    {
        "ttyd": {
            "instances": {
                "ttyd.ttyd": {
                    "running": True,
                    "pid": 4711,
                    "command": ["/usr/bin/ttyd", "-i", "br-lan", "/bin/login"],
                    "term_timeout": 5,
                    "respawn": {"threshold": 3600, "timeout": 5, "retry": 5},
                    "respawn_count": 2,
                },
                "ttyd.tls": {
                    "running": False,
                    "command": ["/usr/bin/ttyd", "-p", "7682", "/bin/login"],
                    "term_timeout": 5,
                    "exit_code": 1,
                },
            }
        },
        "dnsmasq": {
            "instances": {
                "cfg01411c": {
                    "running": True,
                    "pid": 2844,
                    "command": ["/usr/sbin/dnsmasq", "-k"],
                    "respawn_policy": {"min": 5, "max": 3600, "multiplier": 2},
                    "jail": {"name": "dnsmasq", "procfs": True},
                },
            }
        },
    }
)


def _router(
    monkeypatch: pytest.MonkeyPatch, answer: str, *, batch: str = ""
) -> tuple[Router, list[str]]:
    """Return a router whose shell answers ``answer``, and its commands.

    A uci batch is answered ``batch``, what uci says of it. The list
    takes each command the router is given.
    """
    router = Router.__new__(Router)
    commands: list[str] = []

    def run(command: str) -> str:
        commands.append(command)
        return batch if command.startswith("uci batch") else answer

    monkeypatch.setattr(router, "run", run)
    return router, commands


def test_instances_are_procd_s_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    router, commands = _router(monkeypatch, json.dumps(LISTED))
    assert router.instances("ttyd") == {
        "ttyd.ttyd": Instance(
            pid=4711,
            command=("/usr/bin/ttyd", "-i", "br-lan", "/bin/login"),
            respawns=2,
            respawning=True,
            jailed=False,
        ),
        "ttyd.tls": Instance(
            pid=None,
            command=("/usr/bin/ttyd", "-p", "7682", "/bin/login"),
            respawns=0,
            respawning=False,
            jailed=False,
        ),
    }
    assert commands == ['ubus call service list \'{"name": "ttyd"}\'']


def test_every_service_s_instances_are_procd_s(monkeypatch: pytest.MonkeyPatch) -> None:
    router, commands = _router(monkeypatch, json.dumps(LISTED))
    services = router.services()
    assert set(services) == {"ttyd", "dnsmasq"}
    assert services["ttyd"] == router.instances("ttyd")
    assert services["dnsmasq"] == {
        "cfg01411c": Instance(
            pid=2844,
            command=("/usr/sbin/dnsmasq", "-k"),
            respawns=0,
            respawning=True,
            jailed=True,
        )
    }
    assert commands[0] == "ubus call service list"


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


BATCH = "set uhttpd.main.cert='c'\nset dhcp.router=domain"
# The batch as the router's shell is given it: what uci says of it is
# its answer, and what it prints of a line it takes (a new section's
# name) is not.
APPLIED = f"uci batch 2>&1 >/dev/null <<'EOF'\n{BATCH}\nEOF"


def test_a_batch_is_committed_to_each_package(monkeypatch: pytest.MonkeyPatch) -> None:
    router, commands = _router(monkeypatch, "")
    router.uci(BATCH, "uhttpd", "dhcp")
    assert commands == [APPLIED, "uci commit uhttpd && uci commit dhcp"]


def test_a_batch_uci_refuses_a_line_of_is_reverted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # uci's batch ends well whatever line it refuses: what it says of
    # one fails the batch, and its changes are taken back.
    router, commands = _router(monkeypatch, "", batch="uci: Invalid argument")
    with pytest.raises(AssertionError, match="uci refused the batch: uci: Invalid"):
        router.uci(BATCH, "uhttpd", "dhcp")
    assert commands == [APPLIED, "uci revert uhttpd && uci revert dhcp"]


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


# What the loader's stand-in records of two requests: the first a
# marked command's process waited on; the second one without a mark, its
# name with a space in it, and one with the mark.
RECORDS = """request -q -- netdev-pppoe-wan
asker checks ip
request -q -- netdev-
asker  a daemon
asker checks bpftool
"""


def test_a_module_request_is_recorded_with_who_waited_on_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router, _ = _router(monkeypatch, RECORDS)
    with module_requests(router) as requested:
        requests = requested()
    assert requests == [
        ModuleRequest("-q -- netdev-pppoe-wan", (("checks", "ip"),)),
        ModuleRequest("-q -- netdev-", (("", "a daemon"), ("checks", "bpftool"))),
    ]
    assert [request.was_asked_by("checks") for request in requests] == [True, True]
    assert [request.was_asked_by("") for request in requests] == [False, True]


def test_a_marked_command_s_processes_carry_the_mark() -> None:
    command = marked("the checks", f"sh -c 'echo \"${ASKER}\"'")
    shown = process.run("/bin/sh", "-c", command)
    assert shown == "the checks\n"


def _endpoint(
    monkeypatch: pytest.MonkeyPatch, answer: dict[str, object]
) -> tuple[Router, list[dict[str, object]]]:
    """Return a router whose ubus endpoint answers ``answer``.

    The list returned beside it takes each JSON-RPC request the
    endpoint is sent.
    """
    router = Router.__new__(Router)
    requests: list[dict[str, object]] = []

    def http(path: str, *, data: bytes, timeout: float) -> tuple[int, str]:
        del timeout  # test_a_call_waits_as_long_as_it_is_told
        assert path == "/ubus"
        requests.append(json.loads(data))
        return HTTPStatus.OK, json.dumps(answer)

    monkeypatch.setattr(router, "http", http)
    return router, requests


def test_a_call_answers_ubus_s_status_and_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router, requests = _endpoint(
        monkeypatch, {"jsonrpc": "2.0", "id": 1, "result": [0, {"slot": "a"}]}
    )
    assert router.ubus("f" * 32, "luci.orbyt", "slots") == (0, {"slot": "a"})
    assert requests == [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "call",
            "params": ["f" * 32, "luci.orbyt", "slots", {}],
        }
    ]


def test_a_call_waits_as_long_as_it_is_told(monkeypatch: pytest.MonkeyPatch) -> None:
    router = Router.__new__(Router)
    waited: list[float] = []

    def http(path: str, *, data: bytes, timeout: float) -> tuple[int, str]:
        del path, data
        waited.append(timeout)
        return HTTPStatus.OK, json.dumps({"jsonrpc": "2.0", "id": 1, "result": [0]})

    monkeypatch.setattr(router, "http", http)
    router.ubus("f" * 32, "luci.orbyt", "releases")
    router.ubus("f" * 32, "luci.orbyt", "releases", timeout=120)
    assert waited == [30, 120]


def test_a_call_without_data_answers_its_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router, _ = _endpoint(monkeypatch, {"jsonrpc": "2.0", "id": 1, "result": [4]})
    assert router.ubus("f" * 32, "luci.orbyt", "pod", {"name": "x"}) == (4, {})


def test_a_call_the_session_may_not_make_is_denied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router, _ = _endpoint(
        monkeypatch,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "error": {"code": -32002, "message": "Access denied"},
        },
    )
    assert router.ubus(NULL_SESSION, "luci.orbyt", "slots") == (ACCESS_DENIED, {})


def test_luci_s_login_is_root_s_in_the_null_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router, requests = _endpoint(
        monkeypatch,
        {"jsonrpc": "2.0", "id": 1, "result": [0, {"ubus_rpc_session": "e" * 32}]},
    )
    assert router.luci_session() == "e" * 32
    assert requests[0]["params"] == [
        NULL_SESSION,
        "session",
        "login",
        {"username": "root", "password": ""},
    ]
