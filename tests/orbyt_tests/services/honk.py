"""honk, a backend of the proxy: its eBPF datapath and its service."""

from typing import TYPE_CHECKING

from orbyt_tests.device.paths import scratch
from orbyt_tests.device.storage import MOUNT
from orbyt_tests.model.repository import feed_variable
from orbyt_tests.services.backend import LIFELINES, QUEUE_OWNED, Backend
from orbyt_tests.services.hooks import hooks

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router

# honk's LAN programs on a bridge (br-lan, podman0), and on a device
# without Ethernet headers (tailscale0, wg0).
HONK_LAN_L2 = frozendict(
    {"tcx/ingress": ["lan_ingress_l2"], "tcx/egress": ["lan_egress_l2"]}
)
HONK_LAN_L3 = frozendict(
    {"tcx/ingress": ["lan_ingress_l3"], "tcx/egress": ["lan_egress_l3"]}
)
# honk's WAN programs on pppoe-wan, the default route's device, which
# has no Ethernet headers (honk-router-traffic D1).
HONK_WAN = frozendict(
    {"tcx/ingress": ["wan_ingress_l3"], "tcx/egress": ["wan_egress_l3"]}
)
# Whether honk's WAN programs sit on the device of the router's default
# route, if there is one: honk's own test, which its health check runs.
HONK_HOLDS_WAN = (
    ". /lib/functions/honk.sh && wan=$(honk_wan)"
    ' && { [ -z "$wan" ] || honk_holds "$wan" wan; }'
)
# Whether any of honk's programs is left on a device.
HONK_PROGRAMS_LEFT = (
    "bpftool net show"
    " | grep -q -E ' tcx/(ingress|egress) (lan|wan)_(ingress|egress)_l[23] '"
)
# honk's own nftables table: the NFQUEUE hook of ambiguous LAN UDP.
HONK_NFQUEUE_TABLE = "inet honk_nfqueue"
# honk's queue, which its table hands the ambiguous flows to.
HONK_QUEUE = 320


def _honk_ready(router: Router, pid: str) -> bool:
    """Return whether the honk of ``pid`` has set up its datapath.

    That is its programs on br-lan and on the WAN, if the router has a
    default route, its NFQUEUE table and its own binding of the queue: a
    honk that is stopping keeps its programs for a while, a new one
    installs its table a moment after its programs, and a honk that was
    killed leaves its table behind (fail-closed) without a queue.
    """
    return (
        hooks(router, "br-lan") == HONK_LAN_L2
        and router.returncode(HONK_HOLDS_WAN) == 0
        and router.returncode(f"nft list table {HONK_NFQUEUE_TABLE} >/dev/null") == 0
        and router.returncode(f"pid={pid} queue={HONK_QUEUE}; {QUEUE_OWNED}") == 0
    )


HONK = Backend(
    name="honk",
    program="/usr/bin/honk-core",
    version="honk-core --version",
    # The release the package pins, as honk names it: its tag without
    # the v (the package's version spells it as apk does, which honk
    # does not).
    release=feed_variable("net/honk", "HONK_TAG").removeprefix("v"),
    rendered="/etc/honk/config.dae",
    state=frozendict(
        {
            "data disk": f"{MOUNT}/honk/state/honk.db",
            "RAM": scratch("lib/honk/state/honk.db"),
        }
    ),
    left=HONK_PROGRAMS_LEFT,
    shown="bpftool net show",
    lan_bridge=HONK_LAN_L2,
    lan_tunnel=HONK_LAN_L3,
    wan=HONK_WAN,
    tables=(HONK_NFQUEUE_TABLE,),
    lifelines=LIFELINES,
    ready=_honk_ready,
    web_ui="/ui/",
)
