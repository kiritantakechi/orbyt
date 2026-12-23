"""network/proxy-engine: the proxy's model, its subscriptions and nodes.

The engine, orbyt-proxy, reads the test model, in one file or two, and
refuses one it cannot take. It fetches a subscription that the emulated
internet's HTTPS stand-in serves (orbyt_tests.sandbox.subscriptions)
from an address the test model sends through the proxy, and renders the
backend's configuration (proxy.BACKEND) from the model with the
subscription's nodes: the socks5 exit, under the provider's name for it,
and a node neither backend dials. ``orbyt-proxy use`` switches the
proxy from the backend under test to the other and back. The proxy's
page, luci-app-orbyt-proxy, is called as it calls its backend: each of
its operations but status runs detached, so a test waits for what it
does.
"""

import json
import re
import shlex
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_ORBYT_PROXY, page_answer
from orbyt_tests.device.paths import scratch
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import subscriptions
from orbyt_tests.sandbox.internet import RELEASES
from orbyt_tests.sandbox.topology import PROXIED_TARGET, PROXY, PROXY_PORT
from orbyt_tests.services.honk import HONK
from orbyt_tests.services.proxy import (
    BACKEND,
    BACKENDS,
    PROXIED,
    PROXY_ENGINE,
    PROXY_EXIT,
    PROXY_MODEL,
    PROXY_MODEL_FILE,
    PROXY_SELECTION,
    PROXY_TIMEOUT,
    proxy_model,
    proxy_pid,
    proxy_rendered,
    proxy_start,
    wait_proxy,
    wait_proxy_gone,
)
from orbyt_tests.services.proxy_api import (
    PROXIED_HOST,
    PROXY_API,
    PROXY_API_PORT,
    PROXY_API_TOKEN,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.services.online import Online

CAPABILITY = "network/proxy-engine"
SUBSCRIPTION = "provider"
SUBSCRIPTION_URL = f"https://{RELEASES[0]}/subscriptions/{SUBSCRIPTION}"
# The provider's names for its nodes: the socks5 exit, and a WireGuard
# node, a scheme neither backend dials.
NODE = "Provider-01"
UNDIALABLE = "Provider-WG"
LINKS = (
    f"socks5://{PROXY[0]}:{PROXY_PORT}#{NODE}",
    f"wireguard://bm90LWEta2V5@{PROXY[0]}:51820#{UNDIALABLE}",
)
# The test model with the subscription's nodes alone.
MODEL = proxy_model(nodes=(), subscriptions={SUBSCRIPTION: SUBSCRIPTION_URL})
# The engine's copies of the subscriptions, and its hourly update.
CACHE = "/etc/orbyt-proxy-cache"
HOURLY_UPDATE = f"17 * * * * {PROXY_ENGINE} --syslog update"
# A key the model does not know, in its table of general settings; a
# model that routes to a group it does not declare.
UNKNOWN_KEY = "lan_interface"
UNKNOWN_KEY_MODEL = PROXY_MODEL.replace(
    "[general]\n", f'[general]\n{UNKNOWN_KEY} = "br-lan"\n', 1
)
MISSING_GROUP = "no-such-group"
REFUSED_MODEL = PROXY_MODEL.replace('to = "proxy"', f'to = "{MISSING_GROUP}"', 1)
# The outbounds of sing-box's that dial no node: its groups, direct and
# block.
SING_BOX_NOT_NODES = frozenset({"selector", "urltest", "direct", "block"})
# The backend the switch goes to, and back from.
OTHER = next(backend for backend in BACKENDS.values() if backend is not BACKEND)
# The lock a run of the engine that fetches or switches takes, and a
# fifo whose reader holds it for a test.
ENGINE_LOCK = "/var/lock/orbyt-proxy"
LOCK_HELD = scratch("proxy-lock-held")
# The page's operations that wait while such a run, or an action of the
# backend's service, goes on; each with its arguments.
WAITING = {
    "start": {},
    "stop": {},
    "restart": {},
    "update": {},
    "use": {"backend": OTHER.name},
}


@pytest.fixture
def proxy_restored(proxy: Online) -> Iterator[Online]:
    """Restore the test model after a test alters it."""
    yield proxy
    proxy_start(proxy.router)


@pytest.fixture
def subscribed(proxy: Online, trusted_ca: Online) -> Iterator[Online]:
    """Offer the subscription; run the backend with the model naming it.

    Nothing is fetched yet: the backend's proxy group has no node. The
    test model comes back after the test.
    """
    del trusted_ca  # the stand-in's certificate
    root = proxy.network.layout.releases
    subscriptions.offer(root, SUBSCRIPTION, LINKS)
    proxy.router.run(f"rm -rf {CACHE}")
    proxy_start(proxy.router, MODEL)
    yield proxy
    subscriptions.withdraw(root, SUBSCRIPTION)
    proxy.router.run(f"rm -rf {CACHE}")
    proxy_start(proxy.router)


def _update(online: Online) -> str:
    """Run the engine's hourly update now; return what it said."""
    return online.router.run(f"{PROXY_ENGINE} update 2>&1")


def _dialed(online: Online) -> set[str]:
    """Return the nodes the backend's configuration dials, by name."""
    rendered = online.router.run(f"cat {BACKEND.rendered}")
    if BACKEND is HONK:
        return set(re.findall(r"^\s*'([^']+)': '[a-z0-9]+://", rendered, re.MULTILINE))
    return {
        outbound["tag"]
        for outbound in json.loads(rendered)["outbounds"]
        if outbound["type"] not in SING_BOX_NOT_NODES
    }


def _through_node(online: Online) -> bool:
    """Return whether the proxied target sees the node's address.

    False while the backend refuses the connection: its proxy group has
    no node yet.
    """
    try:
        seen = online.client().probe("tcp", PROXIED_TARGET[0])
    except subprocess.CalledProcessError:
        return False
    return seen["address"] == PROXY[0]


def _proxied(online: Online) -> None:
    """Wait until the proxied target is reached through the node.

    The backend takes a reload's configuration once it has read it.
    """
    until(
        lambda: _through_node(online),
        timeout=PROXY_TIMEOUT,
        what="the proxied target through the subscription's node",
    )


@spec(CAPABILITY, "Subscriptions fetched direct", "A subscription at a proxied address")
def test_a_subscription_is_fetched_direct(subscribed: Online) -> None:
    online = subscribed
    root = online.network.layout.releases
    assert RELEASES[1] in PROXIED
    said = _update(online)
    # From the router's WAN address, not the proxy node's, though the
    # rules send the stand-in's address through the proxy.
    assert subscriptions.fetched_from(root, SUBSCRIPTION) == [online.wan_address], said
    assert NODE in _dialed(online), said
    _proxied(online)


@spec(CAPABILITY, "Subscriptions fetched when due", "An update within the interval")
def test_a_subscription_is_fetched_once_an_interval(subscribed: Online) -> None:
    online = subscribed
    root = online.network.layout.releases
    _update(online)
    _update(online)
    assert len(subscriptions.fetched_from(root, SUBSCRIPTION)) == 1
    # The update runs every hour, from root's crontab.
    assert HOURLY_UPDATE in online.router.run("cat /etc/crontabs/root").splitlines()


@spec(CAPABILITY, "A failed fetch keeps the last good copy", "A subscription gone")
def test_a_failed_fetch_keeps_the_nodes(subscribed: Online) -> None:
    online = subscribed
    router = online.router
    _update(online)
    _proxied(online)
    rendered = router.run(f"sha256sum {BACKEND.rendered}")
    subscriptions.withdraw(online.network.layout.releases, SUBSCRIPTION)
    said = router.run(f"{PROXY_ENGINE} fetch --all 2>&1; echo status=$?")
    assert said.endswith("status=1"), said
    assert "HTTP status 404" in said, said
    assert "its last good copy stays" in said, said
    # The copy holds the provider's credentials for its nodes: root's
    # alone, in a directory of root's alone.
    copy = f"{CACHE}/{SUBSCRIPTION}.links"
    assert router.listed(copy) == ("-rw-------", "0", "0")
    assert router.run(f"ls -ldn {CACHE}").split()[:1] == ["drwx------"]
    _update(online)
    assert router.run(f"sha256sum {BACKEND.rendered}") == rendered
    assert _through_node(online)


@spec(
    CAPABILITY,
    "Nodes the backend cannot dial left out, named",
    "A subscription with a node the backend does not dial",
)
def test_a_node_the_backend_does_not_dial_is_named(subscribed: Online) -> None:
    online = subscribed
    said = _update(online)
    assert "left out" in said, said
    assert UNDIALABLE in said, said
    assert UNDIALABLE not in online.router.run(f"cat {BACKEND.rendered}")
    assert _dialed(online) == {NODE}


@spec(CAPABILITY, "One model for the proxy", "A model in two files")
def test_a_model_in_two_files_is_one(proxy: Online) -> None:
    # The rules in one file, the node and the API's token in another.
    rules = proxy_model(nodes=())
    secrets = f"[[node]]\nlink = {json.dumps(PROXY_EXIT)}\n{PROXY_API}"
    files = {"10-rules.toml": rules, "20-secrets.toml": secrets}
    whole = proxy_rendered(proxy.router, PROXY_MODEL + PROXY_API)
    assert proxy_rendered(proxy.router, files) == whole
    # A value set in both is refused, naming the second.
    twice = {**files, "30-again.toml": '[general]\nlog_level = "info"\n'}
    said = proxy.router.run(
        "dir=$(mktemp -d) && umask 077"
        + "".join(
            f' && printf %s {shlex.quote(text)} >"$dir/{name}"'
            for name, text in twice.items()
        )
        + f' && {PROXY_ENGINE} --model "$dir" check 2>&1; echo status=$?; rm -rf "$dir"'
    )
    assert said.endswith("status=1"), said
    assert "general.log_level is set again in" in said, said
    assert "30-again.toml" in said, said


@spec(CAPABILITY, "One model for the proxy", "A key the model does not know")
def test_an_unknown_key_is_refused(proxy_restored: Online) -> None:
    router = proxy_restored.router
    rendered = router.run(f"sha256sum {BACKEND.rendered}")
    said = router.run(
        f"umask 077 && printf %s {shlex.quote(UNKNOWN_KEY_MODEL)} >{PROXY_MODEL_FILE}"
        f" && {PROXY_ENGINE} render 2>&1; echo status=$?"
    )
    assert said.endswith("status=1"), said
    assert f"{PROXY_MODEL_FILE} is no part of a model" in said, said
    assert f"unknown field `{UNKNOWN_KEY}`" in said, said
    assert router.run(f"sha256sum {BACKEND.rendered}") == rendered


@spec(
    CAPABILITY,
    "The backend's configuration rendered from the model",
    "A model that does not render",
)
def test_a_model_that_does_not_render_leaves_the_last(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    rendered = router.run(f"sha256sum {BACKEND.rendered}")
    running = proxy_pid(router)
    router.run(
        f"umask 077 && printf %s {shlex.quote(REFUSED_MODEL)} >{PROXY_MODEL_FILE}"
        f" && {BACKEND.service} restart"
    )
    wait_proxy(router, replacing=running)
    assert router.run(f"sha256sum {BACKEND.rendered}") == rendered
    assert router.has_logged("the proxy's model does not render", by=BACKEND.name)
    assert router.has_logged(f'"{MISSING_GROUP}" is no group', by="orbyt-proxy")
    assert online.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]


def _use(online: Online, name: str) -> str:
    """Switch the proxy to the backend ``name``; return what it said."""
    return online.router.run(f"{PROXY_ENGINE} use {name} 2>&1")


@spec(CAPABILITY, "One backend at a time", "Switch the backend")
def test_switching_the_backend_moves_the_proxy(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    running = proxy_pid(router)
    said = _use(online, OTHER.name)
    try:
        assert router.run(f"uci get {PROXY_SELECTION}") == OTHER.name, said
        # The backend that ran is stopped and disabled, its datapath
        # gone, and the other runs from the same model.
        assert router.returncode(f"{BACKEND.service} enabled") != 0, said
        assert router.returncode(BACKEND.left) != 0, said
        assert router.returncode(f"{OTHER.service} enabled") == 0, said
        until(
            lambda: router.returncode(f"{OTHER.service} holds") == 0,
            timeout=PROXY_TIMEOUT,
            what=f"{OTHER.name} holding the proxy's traffic",
        )
        until(
            lambda: _through_node(online),
            timeout=PROXY_TIMEOUT,
            what=f"the proxied target through the node under {OTHER.name}",
        )
        # A backend not selected refuses to start, saying why.
        router.run(f"{BACKEND.service} start")
        assert router.has_logged(
            f"the proxy's backend is {OTHER.name}: {BACKEND.name} does not start",
            by=BACKEND.name,
        )
        assert not proxy_pid(router)
    finally:
        said = _use(online, BACKEND.name)
    wait_proxy(router, replacing=running)
    assert router.run(f"uci get {PROXY_SELECTION}") == BACKEND.name, said
    assert router.returncode(f"{OTHER.service} enabled") != 0, said
    assert router.returncode(OTHER.left) != 0, said


@spec(
    CAPABILITY,
    "One backend at a time",
    "Switch to a backend the model does not render for",
)
def test_a_switch_the_model_refuses_changes_nothing(proxy_restored: Online) -> None:
    router = proxy_restored.router
    running = proxy_pid(router)
    router.run(
        f"umask 077 && printf %s {shlex.quote(REFUSED_MODEL)} >{PROXY_MODEL_FILE}"
    )
    said = router.run(f"{PROXY_ENGINE} use {OTHER.name} 2>&1; echo status=$?")
    assert said.endswith("status=1"), said
    assert f'"{MISSING_GROUP}" is no group' in said, said
    assert router.run(f"uci get {PROXY_SELECTION}") == BACKEND.name
    assert proxy_pid(router) == running
    assert router.returncode(f"{OTHER.service} enabled") != 0


def _shown(router: Router) -> JSONObject:
    """Return what the proxy's page shows."""
    return page_answer(router, LUCI_ORBYT_PROXY, "status")


def _shown_holding(router: Router) -> JSONObject:
    """Return what the proxy's page shows once the backend holds.

    A reload, as after an update, has sing-box build its datapath anew,
    and the page shows it starting for the seconds that takes.
    """

    def holding() -> JSONObject | None:
        shown = _shown(router)
        return shown if shown["holds"] else None

    return until(
        holding,
        timeout=PROXY_TIMEOUT,
        what=f"the page showing {BACKEND.name} holding the proxy's traffic",
        notes=lambda: [json.dumps(_shown(router), indent=2)],
    )


def _service(router: Router, backend: str) -> JSONObject:
    """Return what the proxy's page shows of ``backend``'s service."""
    return next(
        service for service in _shown(router)["backends"] if service["name"] == backend
    )


def _acted(
    router: Router, operation: str, arguments: Mapping[str, object] | None = None
) -> JSONObject:
    """Return the page's answer to ``operation``, called as it calls it.

    That is once nothing it waits for runs any longer.
    """
    until(
        lambda: not _shown(router)["busy"],
        timeout=PROXY_TIMEOUT,
        what="no run of the engine, no action of the backend's service",
    )
    return page_answer(router, LUCI_ORBYT_PROXY, operation, arguments)


@spec(CAPABILITY, "The proxy in the web interface", "The proxy's state")
def test_the_page_shows_the_proxy(subscribed: Online) -> None:
    online = subscribed
    router = online.router
    proxy_start(router, MODEL + PROXY_API)
    _update(online)
    shown = _shown_holding(router)
    assert shown["engine"] is True, shown
    assert shown["backend"] == BACKEND.name, shown
    assert {
        service["name"]: (service["installed"], service["enabled"], service["running"])
        for service in shown["backends"]
    } == {BACKEND.name: (True, True, True), OTHER.name: (True, False, False)}
    assert shown["busy"] is False, shown
    # The subscription as the update left it, and the node each backend
    # leaves out.
    model = shown["model"]
    assert model.get("error") is None, model
    now = int(router.run("date +%s"))
    [subscription] = model["subscriptions"]
    assert subscription["name"] == SUBSCRIPTION
    assert subscription["nodes"] == len(LINKS)
    assert now - PROXY_TIMEOUT <= subscription["fetched"] <= now, (now, subscription)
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
    _update(online)
    # Fetched again, though its copy is fresh, which the hourly update
    # would leave: twice in all.
    assert _acted(router, "update") == {"ok": True}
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
    _proxied(online)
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
        assert _acted(router, "use", {"backend": OTHER.name}) == {"ok": True}
        until(
            lambda: (
                (shown := _shown(router))["backend"] == OTHER.name and shown["holds"]
            ),
            timeout=PROXY_TIMEOUT,
            what=f"the page showing {OTHER.name} holding the proxy's traffic",
        )
        assert _service(router, BACKEND.name)["enabled"] is False
        assert _service(router, OTHER.name)["enabled"] is True
        assert router.has_logged(
            f"{OTHER.name} is the proxy's backend now", by="orbyt-proxy"
        )
        until(
            lambda: _through_node(online),
            timeout=PROXY_TIMEOUT,
            what=f"the proxied target through the node under {OTHER.name}",
        )
    finally:
        said = _use(online, BACKEND.name)
    wait_proxy(router, replacing=running)
    assert _shown(router)["backend"] == BACKEND.name, said


@spec(CAPABILITY, "The proxy in the web interface", "The proxy's service from the page")
def test_the_page_runs_the_proxy_s_service(proxy_restored: Online) -> None:
    router = proxy_restored.router
    running = proxy_pid(router)
    assert _acted(router, "restart") == {"ok": True}
    wait_proxy(router, replacing=running)
    assert _acted(router, "stop") == {"ok": True}
    wait_proxy_gone(router)
    until(
        lambda: not _service(router, BACKEND.name)["running"],
        timeout=PROXY_TIMEOUT,
        what=f"the page showing {BACKEND.name} stopped",
    )
    assert _shown(router)["holds"] is False
    assert _acted(router, "start") == {"ok": True}
    wait_proxy(router)
    _shown_holding(router)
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
