"""The transparent proxy under test: its backend, its model, its state.

``BACKEND`` is the backend the tests run against, which
$ORBYT_PROXY_BACKEND names. The engine renders its configuration from
the proxy's model (``proxy_model``), which ``proxy_start`` installs.
"""

import json
import os
import shlex
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.device.pages import LUCI_ORBYT_PROXY, page_answer
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.internet import RELEASES
from orbyt_tests.sandbox.isp import RESOLVER
from orbyt_tests.sandbox.netprobe import HTTP_PORT
from orbyt_tests.sandbox.topology import (
    DIRECT_TARGET,
    DNS_PORT,
    LANDING,
    PROXIED_TARGET,
    PROXY,
    PROXY_PORT,
)
from orbyt_tests.services.honk import HONK
from orbyt_tests.services.sing_box import SING_BOX

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.services.backend import Backend

# How long the backend may take to end, whose stop returns once it has,
# and to set up its datapath; and to follow a device of the LAN side or
# a new WAN.
PROXY_TIMEOUT = 120
BIND_TIMEOUT = 60
# How long a backend that is slow to end is held still, in seconds.
SLOW_STOP = 5
# The LAN side the proxy takes: honk binds the ports of a bridge with
# it, sing-box takes the LAN side's devices by name, and its own traffic
# by lo.
LAN_SIDE = ("br-lan", "podman0", "tailscale0", "wg0")
# The users of their own that lifelines (backend.LIFELINES) run as.
LIFELINE_USERS = frozendict(
    {
        "ntpd": "ntp",
        "dnsmasq": "dnsmasq",
        "derper": "derper",
        "cloudflared": "cloudflared",
    }
)
# Test proxy routing policy: route PROXIED_TARGET and the Releases
# stand-in through the SOCKS5 exit node and send all other destinations
# direct. Point node healthchecks at the sandbox HTTP probe server so
# the exit node stays marked healthy offline.
PROXIED = (*PROXIED_TARGET, RELEASES[1])
# Domain suffix routed through the proxy; keeps first-packet UDP domain
# classification active via NFQUEUE.
PROXIED_DOMAIN = "example.org"
# Router paths for active proxy models, shipped fallback defaults, the
# orbyt-proxy engine binary, and the UCI backend selector option.
PROXY_MODEL_DIR = "/etc/orbyt-proxy"
SHIPPED_MODEL_DIR = "/usr/share/orbyt-proxy"
PROXY_MODEL_FILE = f"{PROXY_MODEL_DIR}/proxy.toml"
PROXY_ENGINE = "/usr/bin/orbyt-proxy"
PROXY_SELECTION = "orbyt-proxy.proxy.backend"
# Primary SOCKS5 exit node and chained landing node accepting traffic
# exclusively from PROXY_EXIT.
PROXY_EXIT = f"socks5://{PROXY[0]}:{PROXY_PORT}#exit"
PROXY_LANDING = f"socks5://{LANDING}:{PROXY_PORT}#landing"
BACKENDS = frozendict({backend.name: backend for backend in (SING_BOX, HONK)})
# Environment variable selecting the proxy backend for the active suite.
BACKEND_ENV = "ORBYT_PROXY_BACKEND"


def backend_under_test(environ: Mapping[str, str] = os.environ) -> Backend:
    """Return the ``Backend`` selected by ``$ORBYT_PROXY_BACKEND``.

    Defaults to ``sing-box`` when unset or empty.
    """
    name = environ.get(BACKEND_ENV) or SING_BOX.name
    try:
        return BACKENDS[name]
    except KeyError:
        msg = f"${BACKEND_ENV} is {name!r}: the proxy's backends are " + (
            " and ".join(BACKENDS)
        )
        raise LookupError(msg) from None


BACKEND = backend_under_test()
# Pytest marker for tests running across every supported proxy backend.
EACH_BACKEND = pytest.mark.proxy_backend(*BACKENDS)
# Alternate backend targeted by live backend-switch tests.
OTHER = next(backend for backend in BACKENDS.values() if backend is not BACKEND)


def proxy_model(
    proxied: Sequence[str] = PROXIED,
    domains: Sequence[str] = (),
    *,
    fallback: str = "direct",
    nodes: Sequence[str] = (PROXY_EXIT,),
    subscriptions: Mapping[str, str] = frozendict(),
) -> str:
    """Render a TOML ``orbyt-proxy`` test model.

    Routes ``proxied`` CIDRs/IPs and ``domains`` suffixes to group
    ``"proxy"`` (populated from ``nodes`` and ``subscriptions``) and
    sends remaining traffic to ``fallback``.
    """
    sources = "".join(
        f"\n[[subscription]]\nname = {json.dumps(name)}\nurl = {json.dumps(url)}\n"
        for name, url in subscriptions.items()
    ) + "".join(f"\n[[node]]\nlink = {json.dumps(link)}\n" for link in nodes)
    rules = "".join(
        f'\n[[route.rule]]\n{key} = {json.dumps(list(values))}\nto = "proxy"\n'
        for key, values in (("domain_suffix", domains), ("ip", proxied))
        if values
    )
    return f"""\
[general]
log_level = "debug"
check_interval = "10m"
check_url = "http://{DIRECT_TARGET[0]}:{HTTP_PORT}/"
{sources}
[[group]]
name = "proxy"
nodes = [{{}}]

[route]
final = "{fallback}"
{rules}
[dns]
final = "isp"

[[dns.server]]
name = "isp"
address = "udp://{RESOLVER[0]}:{DNS_PORT}"
"""


PROXY_MODEL = proxy_model()
# Invalid model referencing an unknown group, rejected by orbyt-proxy.
MISSING_GROUP = "no-such-group"
REFUSED_MODEL = PROXY_MODEL.replace('to = "proxy"', f'to = "{MISSING_GROUP}"', 1)
# Model referencing a remote geosite rule-set fetched by the backend.
LISTED_MODEL = f"""{PROXY_MODEL}
[[route.rule]]
geosite = ["cn"]
to = "direct"
"""
# A domain that a rule sends direct, and two models with that rule: one
# that proxies the rest and names a list beside the domain, and one that
# has no rule for the router's own networks. A client may name the
# domain to any address it connects to.
DIRECT_DOMAIN = "example.com"
LISTED_DOMAIN_MODEL = f"""{proxy_model(fallback="proxy")}
[[route.rule]]
domain_suffix = ["{DIRECT_DOMAIN}"]
geosite = ["cn"]
to = "direct"
"""
NAMED_MODEL = f"""{PROXY_MODEL}
[[route.rule]]
domain_suffix = ["{DIRECT_DOMAIN}"]
to = "direct"
"""


def proxy_pid(router: Router) -> str:
    """Return the PID of ``BACKEND``'s running daemon, or ``""``."""
    return router.run(f"pidof {BACKEND.program} || true")


def as_lifeline(router: Router, name: str) -> str:
    """Return a command running ``uclient-fetch`` as lifeline ``name``.

    Copies ``uclient-fetch`` under ``name`` and executes it under the
    lifeline's dedicated UID when applicable so both ``honk`` (process
    comm match) and ``sing-box`` (executable name / UID match) treat its
    connections as direct lifeline traffic bypassing proxy rules.
    """
    directory = scratch("lifeline")
    path = f"{directory}/{name}"
    router.run(f'mkdir -p {directory} && cp "$(command -v uclient-fetch)" {path}')
    user = LIFELINE_USERS.get(name)
    if user is None:
        return path
    return f"start-stop-daemon -S -c {user} -x {path} --"


def wait_proxy(router: Router, *, replacing: str = "") -> None:
    """Wait until one process of the backend has set up its datapath.

    The process ``replacing`` does not count (Backend.ready). A wait
    that ends without it reports the backend's processes, datapath and
    log.
    """

    def is_up() -> bool:
        pid = proxy_pid(router)
        return (
            pid not in {"", replacing} and " " not in pid and BACKEND.ready(router, pid)
        )

    until(
        is_up,
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name}'s datapath",
        notes=lambda: [
            f"{BACKEND.program}: {proxy_pid(router) or 'none'}",
            router.run(BACKEND.shown),
            router.run(BACKEND.log),
        ],
    )


def wait_proxy_gone(router: Router) -> None:
    """Wait until the backend's process and its datapath are gone.

    For a stop that runs detached, as the page's does.
    """
    until(
        lambda: not proxy_pid(router) and router.returncode(BACKEND.left) != 0,
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name} gone",
        notes=lambda: [
            f"{BACKEND.program}: {proxy_pid(router) or 'none'}",
            router.run(BACKEND.shown),
            router.run(
                "ubus call service list"
                f" {shlex.quote(json.dumps({'name': BACKEND.name}))}; true"
            ),
        ],
    )


def proxy_state(router: Router) -> str | None:
    """Return where the backend's running process keeps its state.

    The place is told by the file it holds open there.
    """
    files = router.run(
        f'pid=$(pidof {BACKEND.program}) && ls -l "/proc/${{pid}}/fd" || true'
    )
    return next(
        (place for place, path in BACKEND.state.items() if f"-> {path}" in files),
        None,
    )


def proxy_triggered(router: Router) -> list[dict[str, object]]:
    """Return procd's trigger commands for the backend yet to end.

    The data disk's mount and unmount queue them (move_state).
    """
    return [
        command
        for command in router.trigger_commands()
        if BACKEND.service in str(command["command"])
    ]


def proxy_on(router: Router, place: str) -> None:
    """Wait until the backend has set up its datapath.

    Its state must be in ``place``, with no restart of it queued: the
    data disk's mount and unmount restart it through procd's triggers,
    which may run after the mount or the unmount shows.
    """
    until(
        lambda: proxy_state(router) == place and not proxy_triggered(router),
        timeout=PROXY_TIMEOUT,
        what=f"{BACKEND.name} with its state in {place}",
    )
    wait_proxy(router)


def proxy_start(router: Router, model: str = PROXY_MODEL) -> None:
    """Install ``model`` as the proxy's; enable and restart the backend.

    The backend under test is selected first. The model replaces every
    file of the model's directory, and the engine renders the backend's
    configuration from it before the restart, failing as it fails. Wait
    for the restarted backend.
    """
    running = proxy_pid(router)
    router.run(
        f"uci set {PROXY_SELECTION}={BACKEND.name} && uci commit orbyt-proxy"
        f" && rm -f {PROXY_MODEL_DIR}/*.toml"
        f" && umask 077 && printf %s {shlex.quote(model)} >{PROXY_MODEL_FILE}"
        f" && {PROXY_ENGINE} render"
        f" && {BACKEND.service} enable && {BACKEND.service} restart",
        timeout=PROXY_TIMEOUT,
    )
    wait_proxy(router, replacing=running)


def proxy_restart(router: Router) -> None:
    """Restart the backend; return once its new process serves."""
    running = proxy_pid(router)
    router.run(f"{BACKEND.service} restart", timeout=PROXY_TIMEOUT)
    wait_proxy(router, replacing=running)


def _with_model(router: Router, files: Mapping[str, str], command: str) -> str:
    """Return the output of ``command``, with ``files`` in ``$dir``.

    ``files`` are texts by the files' names, a model of the proxy's.
    They are copied, as dropbear takes no command over 9000 bytes and a
    model may be longer.
    """
    directory = router.run("mktemp -d")
    try:
        with tempfile.TemporaryDirectory() as local:
            for name, text in files.items():
                file = Path(local, name)
                file.write_text(text, encoding="utf-8")
                router.put(file, f"{directory}/{name}")
        return router.run(f"dir={directory}; {command}")
    finally:
        router.run(f"rm -rf {directory}")


def proxy_rendered(router: Router, model: str | Mapping[str, str]) -> str:
    """Return the backend's configuration rendered from ``model``.

    ``model`` is one file's text, or the text of each file by name. The
    engine renders it in a directory of its own, with the backend's
    check, and leaves the router's model and configuration as they are.
    """
    files = {"proxy.toml": model} if isinstance(model, str) else model
    output = f'"$dir/out/{BACKEND.rendered.rpartition("/")[2]}"'
    return _with_model(
        router,
        files,
        f'{PROXY_ENGINE} --model "$dir" --backend {BACKEND.name}'
        f" --output {output} render && cat {output}",
    )


def proxy_refused(router: Router, files: Mapping[str, str]) -> str:
    """Return why the engine refuses the model of ``files``.

    ``files`` are texts by the files' names. The router's own model
    stays as it is. A model that the engine takes fails.
    """
    return _with_model(router, files, f'! {PROXY_ENGINE} --model "$dir" check 2>&1')


def honk_start_raw(router: Router, config: str) -> None:
    """Run honk with ``config``, written on the router.

    honk's start renders nothing from a model that is refused, and honk
    runs the configuration that is there. Enable and restart honk, and
    wait for the restarted honk.
    """
    running = proxy_pid(router)
    router.run(
        f"umask 077 && printf %s {shlex.quote(REFUSED_MODEL)} >{PROXY_MODEL_FILE}"
        f" && printf %s {shlex.quote(config)} >{HONK.rendered}"
        f" && {HONK.service} enable && {HONK.service} restart",
        timeout=PROXY_TIMEOUT,
    )
    wait_proxy(router, replacing=running)


def proxy_stop(router: Router) -> None:
    """Stop and disable the backend."""
    router.run(
        f"{BACKEND.service} stop && {BACKEND.service} disable", timeout=PROXY_TIMEOUT
    )


def proxy_stop_slowly(router: Router) -> None:
    """Stop and disable a backend that takes some seconds to end.

    It is held still for the first of them.
    """
    pid = proxy_pid(router)
    router.run(f"kill -STOP {pid}")
    router.detach(f"sleep {SLOW_STOP}; kill -CONT {pid}")
    proxy_stop(router)


def proxy_update(router: Router) -> str:
    """Run the engine's hourly update now; return what it said."""
    return router.run(f"{PROXY_ENGINE} update 2>&1", timeout=PROXY_TIMEOUT)


def proxy_use(router: Router, name: str) -> str:
    """Switch the proxy to the backend ``name``; return what it said."""
    return router.run(f"{PROXY_ENGINE} use {name} 2>&1", timeout=PROXY_TIMEOUT)


def proxy_acted(
    router: Router, operation: str, arguments: Mapping[str, object] | None = None
) -> JSONObject:
    """Return the answer of the proxy's page to ``operation``.

    The page refuses one while a run of the engine or an action of a
    backend's service goes on, and cron's hourly update may begin at any
    moment: the operation is called until none is in its way.
    """

    def answer() -> JSONObject | None:
        answered = page_answer(router, LUCI_ORBYT_PROXY, operation, arguments)
        return None if answered == {"error": "busy"} else answered

    return until(
        answer,
        timeout=PROXY_TIMEOUT,
        what=f"the proxy's page taking {operation}",
    )
