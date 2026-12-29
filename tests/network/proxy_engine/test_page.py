"""network/proxy-engine: the proxy's page, luci-app-orbyt-proxy.

The tests call its backend as the page does. Each of its operations but
status runs detached, so a test waits for what it does.
"""

import json
from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_ORBYT_PROXY, page_answer
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import subscriptions
from orbyt_tests.services.proxy import (
    BACKEND,
    BACKENDS,
    EACH_BACKEND,
    OTHER,
    PROXY_ENGINE,
    PROXY_SELECTION,
    PROXY_TIMEOUT,
    proxy_acted,
    proxy_pid,
    proxy_start,
    proxy_update,
    proxy_use,
    wait_proxy,
    wait_proxy_gone,
)
from orbyt_tests.services.proxy_api import (
    PROXIED_HOST,
    PROXY_API,
    PROXY_API_PORT,
    PROXY_API_TOKEN,
)
from orbyt_tests.services.subscription import (
    LINKS,
    SUBSCRIBED_MODEL,
    SUBSCRIPTION,
    SUBSCRIPTION_URL,
    UNDIALABLE,
)
from orbyt_tests.services.targets import wait_proxied

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "network/proxy-engine"
# The lock a run of the engine that fetches or switches takes, and a
# fifo whose reader holds it for a test.
ENGINE_LOCK = "/var/run/orbyt-proxy.lock"
LOCK_HELD = scratch("proxy-lock-held")
# The page's operations that wait while such a run, or an action of the
# backend's service, goes on; each with its arguments.
WAITING = frozendict(
    {
        "start": frozendict(),
        "stop": frozendict(),
        "restart": frozendict(),
        "update": frozendict(),
        "use": frozendict({"backend": OTHER.name}),
    }
)


def _shown(router: Router) -> JSONObject:
    """Return what the proxy's page shows."""
    return page_answer(router, LUCI_ORBYT_PROXY, "status")


def _shown_settled(router: Router) -> JSONObject:
    """Return what the proxy's page shows once the proxy has settled.

    The backend holds then, and nothing the page waits for goes on. A
    reload, as after an update, has sing-box build its datapath anew,
    and the page shows it starting for the seconds that takes; cron's
    hourly update may begin at any moment.
    """

    def settled() -> JSONObject | None:
        shown = _shown(router)
        return shown if shown["holds"] and not shown["busy"] else None

    return until(
        settled,
        timeout=PROXY_TIMEOUT,
        what=f"the page showing {BACKEND.name} holding the proxy's traffic at rest",
        notes=lambda: [json.dumps(_shown(router), indent=2)],
    )


def _service(router: Router, backend: str) -> JSONObject:
    """Return what the proxy's page shows of ``backend``'s service."""
    return next(
        service for service in _shown(router)["backends"] if service["name"] == backend
    )


@spec(CAPABILITY, "The proxy in the web interface", "The proxy's state")
def test_the_page_shows_the_proxy(subscribed: Online) -> None:
    online = subscribed
    router = online.router
    proxy_start(router, SUBSCRIBED_MODEL + PROXY_API)
    before = int(router.run("date +%s"))
    prior = _shown_settled(router)["model"]["subscriptions"][0]["fetched"]
    proxy_update(online.router)
    shown = _shown_settled(router)
    assert shown["engine"] is True, shown
    assert shown["backend"] == BACKEND.name, shown
    assert {
        service["name"]: (service["installed"], service["enabled"], service["running"])
        for service in shown["backends"]
    } == {BACKEND.name: (True, True, True), OTHER.name: (True, False, False)}
    # The subscription as the update left it, and the node each backend
    # leaves out.
    model = shown["model"]
    assert model.get("error") is None, model
    after = int(router.run("date +%s"))
    [subscription] = model["subscriptions"]
    assert subscription["name"] == SUBSCRIPTION
    assert subscription["nodes"] == len(LINKS)
    if prior is None:
        assert before <= subscription["fetched"] <= after, (
            before,
            after,
            subscription,
        )
    else:
        assert subscription["fetched"] == prior, (prior, subscription)
        assert 0 < prior <= after, (prior, after, subscription)
    assert subscription["due"] is False
    assert (model["own"], model["nodes"]) == (0, len(LINKS))
    assert {
        backend: [left["node"] for left in nodes]
        for backend, nodes in model["left_out"].items()
    } == {backend: [UNDIALABLE] for backend in BACKENDS}
    # Where the API listens, and the backend's own web UI under it.
    assert shown["api"] == {
        "listen": f"0.0.0.0:{PROXY_API_PORT}",
        "hosts": [PROXIED_HOST],
        "web_ui": BACKEND.web_ui,
    }
    # Nothing secret: not the subscription's address, a node's share
    # link or the API's token.
    engine = json.dumps({"model": model, "api": shown["api"]})
    assert [
        secret
        for secret in (SUBSCRIPTION_URL, *LINKS, PROXY_API_TOKEN)
        if secret in engine
    ] == []


@spec(CAPABILITY, "The proxy in the web interface", "Update from the page")
def test_the_page_fetches_every_subscription(subscribed: Online) -> None:
    online = subscribed
    router = online.router
    root = online.network.layout.releases
    proxy_update(online.router)
    # Fetched again, though its copy is fresh, which the hourly update
    # would leave: twice in all.
    assert proxy_acted(router, "update") == {"ok": True}
    until(
        lambda: len(subscriptions.fetched_from(root, SUBSCRIPTION)) == 2,
        timeout=PROXY_TIMEOUT,
        what="the subscription fetched from the page",
    )
    said = f'subscription "{SUBSCRIPTION}": {len(LINKS)} links, unchanged'
    until(
        lambda: any(said in line for line in _shown(router)["log"]),
        timeout=PROXY_TIMEOUT,
        what="the page's update in the page's log",
    )
    wait_proxied(online)
    # What the backend has logged since, connections among it, is apart
    # from the engine's lines and hides none of them.
    shown = _shown(router)
    process = f" {BACKEND.name}-start["
    assert any(said in line for line in shown["log"]), shown["log"]
    assert not any(process in line for line in shown["log"]), shown["log"]
    assert shown["backend_log"], shown
    assert all(process in line for line in shown["backend_log"]), shown["backend_log"]


@spec(CAPABILITY, "The proxy in the web interface", "Switch from the page")
def test_the_page_switches_the_backend(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    running = proxy_pid(router)
    # Only a backend of the firmware's.
    refused = page_answer(router, LUCI_ORBYT_PROXY, "use", {"backend": "dae"})
    assert refused == {"error": "backend"}
    assert router.run(f"uci get {PROXY_SELECTION}") == BACKEND.name
    try:
        assert proxy_acted(router, "use", {"backend": OTHER.name}) == {"ok": True}
        until(
            lambda: (
                (shown := _shown(router))["backend"] == OTHER.name and shown["holds"]
            ),
            timeout=PROXY_TIMEOUT,
            what=f"the page showing {OTHER.name} holding the proxy's traffic",
        )
        assert _service(router, BACKEND.name)["enabled"] is False
        assert _service(router, OTHER.name)["enabled"] is True
        router.wait_logged(
            f"{OTHER.name} is the proxy's backend; the proxy is on",
            by="orbyt-proxy",
            timeout=PROXY_TIMEOUT,
        )
        wait_proxied(online)
    finally:
        said = proxy_use(online.router, BACKEND.name)
    wait_proxy(router, replacing=running)
    assert _shown(router)["backend"] == BACKEND.name, said


@spec(CAPABILITY, "The proxy in the web interface", "The proxy's service from the page")
def test_the_page_runs_the_proxy_s_service(proxy_restored: Online) -> None:
    router = proxy_restored.router
    running = proxy_pid(router)
    assert proxy_acted(router, "restart") == {"ok": True}
    wait_proxy(router, replacing=running)
    assert proxy_acted(router, "stop") == {"ok": True}
    wait_proxy_gone(router)
    until(
        lambda: not _service(router, BACKEND.name)["running"],
        timeout=PROXY_TIMEOUT,
        what=f"the page showing {BACKEND.name} stopped",
    )
    assert _shown(router)["holds"] is False
    assert proxy_acted(router, "start") == {"ok": True}
    wait_proxy(router)
    _shown_settled(router)
    # Start at boot, off and on again.
    assert page_answer(router, LUCI_ORBYT_PROXY, "disable") == {"ok": True}
    assert router.returncode(f"{BACKEND.service} enabled") != 0
    assert _service(router, BACKEND.name)["enabled"] is False
    assert page_answer(router, LUCI_ORBYT_PROXY, "enable") == {"ok": True}
    assert router.returncode(f"{BACKEND.service} enabled") == 0
    assert _service(router, BACKEND.name)["enabled"] is True


@spec(CAPABILITY, "One run of the engine at a time", "An operation while another runs")
def test_the_page_waits_for_a_run_of_the_engine(proxy: Online) -> None:
    router = proxy.router
    running = proxy_pid(router)
    router.run(f"rm -f {LOCK_HELD} && mkfifo {LOCK_HELD}")
    router.detach(f"flock {ENGINE_LOCK} cat {LOCK_HELD} >/dev/null")
    try:
        until(
            lambda: router.returncode(f"flock -n {ENGINE_LOCK} true") != 0,
            timeout=PROXY_TIMEOUT,
            what="the engine's lock held",
        )
        # A run of the engine waits for the lock, and the page with it.
        router.run(f"{PROXY_ENGINE} --syslog update </dev/null >/dev/null 2>&1 &")
        router.wait_logged(
            "another run of orbyt-proxy goes on: waiting for it",
            by="orbyt-proxy",
            timeout=PROXY_TIMEOUT,
        )
        assert _shown(router)["busy"] is True
        answers = {
            operation: page_answer(router, LUCI_ORBYT_PROXY, operation, arguments)
            for operation, arguments in WAITING.items()
        }
        assert answers == {operation: {"error": "busy"} for operation in WAITING}
    finally:
        router.run(f"timeout 10 sh -c 'echo > {LOCK_HELD}'; rm -f {LOCK_HELD}")
    until(
        lambda: not _shown(router)["busy"],
        timeout=PROXY_TIMEOUT,
        what="the waiting run of the engine done",
    )
    assert router.run(f"uci get {PROXY_SELECTION}") == BACKEND.name
    assert proxy_pid(router) == running
