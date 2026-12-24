"""The share's announcer as ksmbd's service opens it.

The function orbyt-discovery installs for the service (rust-daemons D5),
with procd's functions and network.sh's getters stood in for: what of a
network it announces, and what starts it anew.
"""

from typing import TYPE_CHECKING

from orbyt_tests.model import process
from orbyt_tests.model.repository import REPO_DIR

if TYPE_CHECKING:
    from pathlib import Path

FUNCTION = (
    REPO_DIR
    / "feed/utils/orbyt-daemons/files/orbyt-discovery/lib/functions/orbyt-discovery.sh"
)
NETWORK = "/lib/functions/network.sh"
# base-files' getters of a network's device and addresses, as arguments
# give them, and procd's functions, each a line of what it is asked.
STAND_INS = """\
network_get_device() { eval "$1=br-lan"; }
network_get_ipaddrs() { eval "$1=\\${ipv4}"; }
network_get_ipaddrs6() { eval "$1=\\${ipv6}"; }
uci() { return 1; }
procd_open_instance() { echo "open $*"; }
procd_set_param() { echo "$*"; }
procd_append_param() { echo "$*"; }
procd_add_jail() { echo "jail $*"; }
procd_close_instance() { echo close; }
"""
# The LAN's addresses on a router whose provider delegates a prefix.
IPV4 = "10.0.0.1"
UNIQUE_LOCAL = "fd4e:3a1c:77b2::1"
GLOBAL = "2001:db8:1:2::1"


def _opened(tmp_path: Path, ipv4: str, ipv6: str) -> list[str]:
    """Return what procd is asked for a LAN with these addresses."""
    network = tmp_path / "network.sh"
    network.write_text(STAND_INS, encoding="utf-8")
    text = FUNCTION.read_text(encoding="utf-8")
    assert NETWORK in text
    script = tmp_path / "announcer.sh"
    script.write_text(
        f"set -eu\nipv4='{ipv4}' ipv6='{ipv6}'\n"
        f"{text.replace(NETWORK, str(network))}\norbyt_discovery_instance lan\n",
        encoding="utf-8",
    )
    result = process.result("sh", script)
    assert result.returncode == 0, result.stderr
    return result.stdout.splitlines()


def _addresses(asked: list[str]) -> list[str]:
    """Return the addresses the instance's command announces."""
    option = "command --address "
    return [line.removeprefix(option) for line in asked if line.startswith(option)]


def test_an_address_of_the_provider_s_prefix_is_left_out(tmp_path: Path) -> None:
    asked = _opened(tmp_path, IPV4, f"{GLOBAL} {UNIQUE_LOCAL}")
    assert _addresses(asked) == [IPV4, UNIQUE_LOCAL]


def test_nothing_is_announced_without_an_address_that_stays(tmp_path: Path) -> None:
    assert _opened(tmp_path, "", GLOBAL) == []


def test_a_device_made_anew_starts_the_announcer_anew(tmp_path: Path) -> None:
    assert "netdev br-lan" in _opened(tmp_path, IPV4, "")
