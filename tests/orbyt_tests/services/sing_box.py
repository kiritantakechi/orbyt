"""sing-box, a backend of the proxy: TUN, tables and service."""

from typing import TYPE_CHECKING

from orbyt_tests.device.paths import scratch
from orbyt_tests.device.storage import MOUNT
from orbyt_tests.model.repository import feed_variable
from orbyt_tests.services.backend import QUEUE_OWNED, Backend

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router

# sing-box TUN interface, main table, and TCP fail-closed table.
SING_BOX_TUN = "sing-box0"
SING_BOX_TABLE = "inet sing-box"
SING_BOX_TCP_TABLE = "inet sing-box-tcp"
# Policy routing rule preference steering marked packets into sing-box0.
SING_BOX_RULE = 9001
# Succeeds while any sing-box link, nftables table, or ip rule remains.
SING_BOX_LEFT = (
    f"{{ ip link show dev {SING_BOX_TUN} || nft list table {SING_BOX_TABLE}"
    f" || nft list table {SING_BOX_TCP_TABLE}"
    f' || [ -n "$(ip rule show pref {SING_BOX_RULE})" ]; }} >/dev/null 2>&1'
)
# NFQUEUE number bound by sing-box's pre-match classifier.
SING_BOX_QUEUE = 100


def _sing_box_ready(router: Router, pid: str) -> bool:
    """Return whether the sing-box of ``pid`` has set up its datapath.

    That is its TUN up and its table (its init's ``holds``), its own
    binding of its queue (pre-match) and its DNS listener: a sing-box
    that is starting opens them one after the other.
    """
    return (
        router.returncode("/etc/init.d/sing-box holds") == 0
        and router.returncode(f"pid={pid} queue={SING_BOX_QUEUE}; {QUEUE_OWNED}") == 0
        and router.returncode(f"ss -Hlnup | grep -q '127.0.0.1:5353 .*pid={pid},'") == 0
    )


SING_BOX = Backend(
    name="sing-box",
    program="/usr/bin/sing-box",
    version="sing-box version",
    release=feed_variable("net/sing-box", "PKG_VERSION"),
    rendered="/etc/sing-box/config.json",
    state=frozendict(
        {
            "data disk": f"{MOUNT}/sing-box/cache.db",
            "RAM": scratch("lib/sing-box/cache.db"),
        }
    ),
    left=SING_BOX_LEFT,
    shown=f"ip link show dev {SING_BOX_TUN}; nft list tables; ip rule show; true",
    lan_bridge=frozendict(),
    lan_tunnel=frozendict(),
    wan=frozendict(),
    tables=(SING_BOX_TABLE, SING_BOX_TCP_TABLE),
    lifelines=("ntpd", "dnsmasq", "tailscaled", "derper", "cloudflared"),
    ready=_sing_box_ready,
    web_ui="/dashboard/",
)
