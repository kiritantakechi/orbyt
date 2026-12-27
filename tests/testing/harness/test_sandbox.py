"""testing/harness: the sandbox's daemons, ready before use."""

import contextlib
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.layout import Layout
from orbyt_tests.sandbox.net import Netns, ip
from orbyt_tests.sandbox.topology import Daemon, Namespace, Port

if TYPE_CHECKING:
    from orbyt_tests.sandbox.net import Network

# Creating Netns instances requires user and network namespace unshare.
pytestmark = pytest.mark.test_environment

CAPABILITY = "testing/harness"
# How long the kernel may take to destroy a namespace after its last
# process.
NAMESPACE_GONE = 10
# A server that binds its port a while after it starts.
SLOW_PORT = 7000
SLOW_SERVER = (
    sys.executable,
    "-c",
    (
        "import socket, time; time.sleep(2);"
        f" server = socket.create_server(('', {SLOW_PORT})); time.sleep(60)"
    ),
)


@spec(CAPABILITY, "The sandbox's daemons ready before use", "A daemon slow to bind")
def test_a_daemon_slow_to_bind_is_ready_once_started(tmp_path: Path) -> None:
    listening = ("-Hltn", f"sport = :{SLOW_PORT}")
    with Netns("slow") as netns:
        netns.start(Daemon(SLOW_SERVER, listening=listening), Layout(tmp_path))
        assert netns.run("ss", *listening).strip()


def _namespaces() -> set[str]:
    """Return the network namespaces the sandbox's processes are in."""
    held = set()
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            # A process may end while it is read.
            with contextlib.suppress(OSError):
                held.add(str((entry / "ns" / "net").readlink()))
    return held


@spec(
    CAPABILITY,
    "The sandbox's daemons ready before use",
    "A daemon that exits while it starts",
)
def test_a_namespace_whose_daemon_exits_is_taken_down(network: Network) -> None:
    held = _namespaces()
    broken = Namespace(
        "broken",
        ports=(Port("br-inet"),),
        daemons=(Daemon(("sh", "-c", "echo no configuration >&2; exit 3")),),
    )
    with pytest.raises(RuntimeError, match="broken: sh exited with 3 while starting"):
        network.add(broken)
    assert _namespaces() == held
    # The kernel destroys a namespace, and the veth pairs with an end
    # in it, after its last process.
    until(
        lambda: "v0-broken" not in ip("-o", "link", "show"),
        timeout=NAMESPACE_GONE,
        what="broken's link gone",
    )
