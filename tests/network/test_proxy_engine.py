"""network/proxy-engine: the proxy's model, its subscriptions and nodes.

The engine, orbyt-proxy, reads the test model, in one file or two, and
refuses one it cannot take. It fetches a subscription that the emulated
internet's HTTPS stand-in serves (orbyt_tests.sandbox.subscriptions)
from an address the test model sends through the proxy, and renders the
backend's configuration (datapath.BACKEND) from the model with the
subscription's nodes: the socks5 exit, under the provider's name for it,
and a node neither backend dials. ``orbyt-proxy use`` switches the
proxy from the backend under test to the other and back.
"""

import json
import re
import shlex
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import subscriptions
from orbyt_tests.sandbox.internet import RELEASES
from orbyt_tests.sandbox.net import PROXIED_TARGET, PROXY, PROXY_PORT
from orbyt_tests.services.datapath import (
    BACKEND,
    BACKENDS,
    HONK,
    NATIVE_API,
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
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from orbyt_tests.services.datapath import Online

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
    secrets = f"[[node]]\nlink = {json.dumps(PROXY_EXIT)}\n{NATIVE_API}"
    files = {"10-rules.toml": rules, "20-secrets.toml": secrets}
    whole = proxy_rendered(proxy.router, PROXY_MODEL + NATIVE_API)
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
