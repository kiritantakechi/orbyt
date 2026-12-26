"""What procd holds of the router's services: instances and triggers.

``Router`` lists them; ``set_service`` gives procd a service of the
harness's own, and ``triggers_held`` holds the triggers' commands back
for a test.
"""

import json
import shlex
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.device.paths import scratch
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject

# What holds procd's trigger commands for a test: a service of the
# harness's own, the event its one trigger takes, and the file its
# command waits on; and how long its command may take to start or end,
# behind the commands queued before it.
HOLDER = "orbyt-tests-hold"
HOLD_EVENT = "orbyt-tests.hold"
HOLD = scratch("triggers-held")
HOLD_TIMEOUT = 300


@dataclass(frozen=True, slots=True)
class Instance:
    """An instance of a service, as procd lists it."""

    # The process that runs it; none while it has ended.
    pid: int | None
    command: tuple[str, ...]
    # How often procd started it again after it ended.
    respawns: int
    # Whether procd starts it again when it ends.
    respawning: bool
    # Whether it runs in a jail: its process is then ujail, and the
    # service's own are ujail's children.
    jailed: bool


def instance_of(state: JSONObject) -> Instance:
    """Return an instance as procd's list describes it."""
    return Instance(
        pid=int(state["pid"]) if state.get("running") else None,
        command=tuple(state.get("command", ())),
        respawns=int(state.get("respawn_count", 0)),
        # procd's own respawn, or the policy of newer procd.
        respawning="respawn" in state or "respawn_policy" in state,
        jailed="jail" in state,
    )


def set_service(router: Router, service: JSONObject) -> None:
    """Give procd ``service``, as an init script does.

    Its instances start, or run again if they changed.
    """
    router.run(f"ubus call service set {shlex.quote(json.dumps(service))}")


def delete_service(router: Router, name: str) -> None:
    """Have procd end the service ``name`` and forget it."""
    router.run(f"ubus call service delete {shlex.quote(json.dumps({'name': name}))}")


@contextmanager
def triggers_held(router: Router) -> Generator[None]:
    """Hold the commands of procd's triggers inside the block.

    procd runs them one at a time, in the order they came: a command
    of the harness's own, which waits for a file, holds every one
    that comes after it until the block ends, as a slow service's
    command does on a busy router. On leaving, the held commands
    are free to run, and may still be queued.
    """
    wait = f"while [ -e {HOLD} ]; do sleep 1; done"
    service = {
        "name": HOLDER,
        "triggers": [[HOLD_EVENT, [["run_script", "/bin/sh", "-c", wait]], 0]],
    }
    event = {"type": HOLD_EVENT, "data": {}}
    router.run(f"touch {HOLD}")
    set_service(router, service)
    router.run(f"ubus call service event {shlex.quote(json.dumps(event))}")
    until(
        lambda: "running" in router.triggered(wait),
        timeout=HOLD_TIMEOUT,
        what="procd's trigger commands held",
    )
    try:
        yield
    finally:
        router.run(f"rm -f {HOLD}")
        until(
            lambda: not router.triggered(wait),
            timeout=HOLD_TIMEOUT,
            what="the command holding procd's trigger commands ended",
        )
        delete_service(router, HOLDER)
