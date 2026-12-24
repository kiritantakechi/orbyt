"""The programs on a device's tc hooks, as bpftool shows them.

``hooks`` reads which programs sit on which hook of a device, and
``wan_holds`` says whether a device holds given components' programs in
the order network/tc-hook-order asks: einat's first. honk's own are in
``services.honk``.
"""

import json
from collections import defaultdict
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Mapping

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject

# The programs of each component, as bpftool names them.
EINAT = frozendict({"tcx/ingress": ["ingress_rev_snat"], "tcx/egress": ["egress_snat"]})
QOSIFY = frozendict(
    {"tcx/ingress": ["qosify_classify"], "tcx/egress": ["qosify_classify"]}
)
# qosify without tcx (its option tcx set to 0): cls_bpf filters under
# clsact, which bpftool shows by the filters' names.
QOSIFY_CLSACT = frozendict(
    {
        "clsact/ingress": ["qosify_ingress_ip"],
        "clsact/egress": ["qosify_egress_ip"],
    }
)
# qosify while it shapes the ingress: the classifier that redirects to
# the ifb is a filter under clsact, after every tcx program.
QOSIFY_SHAPING = frozendict(
    {
        "tcx/egress": QOSIFY["tcx/egress"],
        "clsact/ingress": QOSIFY_CLSACT["clsact/ingress"],
    }
)
# pppoe-wan's programs in run order while the proxy is off: einat's
# first, then qosify's.
WAN = frozendict({hook: [*EINAT[hook], *QOSIFY[hook]] for hook in EINAT})


def tc_programs(router: Router, device: str) -> list[JSONObject]:
    """Return bpftool's records of ``device``'s tc hook programs.

    The records are in run order.

    Each names its hook ("kind": "tcx/ingress", "clsact/egress", ...)
    and its program ("name", a cls_bpf filter's own), with the program's
    id ("prog_id" on tcx, "id" on clsact).
    """
    (shown,) = json.loads(router.run(f"bpftool -j net show dev {device}"))
    return cast("list[JSONObject]", shown["tc"])


def hooks(router: Router, device: str) -> dict[str, list[str]]:
    """Return the BPF programs on ``device`` by hook, in run order.

    A hook is named like "tcx/ingress".
    """
    found: dict[str, list[str]] = defaultdict(list)
    for program in tc_programs(router, device):
        found[program["kind"]].append(program["name"])
    return dict(found)


def wan_holds(
    shown: Mapping[str, list[str]], *components: Mapping[str, list[str]]
) -> bool:
    """Return whether a device holds ``components``' programs alone.

    ``shown`` is the device's programs by hook (``hooks``). On each hook
    einat's program, if einat is among ``components``, runs first, and
    the others' after it in either order (network/tc-hook-order): qosify
    and honk attach after the programs already there, so their order is
    the order they came in.
    """
    wanted: dict[str, list[str]] = defaultdict(list)
    for component in components:
        for hook, names in component.items():
            wanted[hook] += names
    if shown.keys() != wanted.keys():
        return False
    for hook, names in shown.items():
        first = EINAT.get(hook, []) if EINAT in components else []
        if names[: len(first)] != first or sorted(names) != sorted(wanted[hook]):
            return False
    return True
