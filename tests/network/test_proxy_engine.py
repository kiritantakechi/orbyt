"""network/proxy-engine: the proxy's model, its subscriptions and nodes.

The engine, orbyt-proxy, reads the test model, in one file or two, and
refuses one it cannot take. It fetches a subscription that the emulated
internet's HTTPS stand-in serves (orbyt_tests.sandbox.subscriptions)
from an address the test model sends through the proxy, and renders
honk's configuration from the model with the subscription's nodes: the
socks5 exit, under the provider's name for it, and a node honk does not
dial.
"""

import json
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
    NATIVE_API,
    PROXIED,
    PROXY_ENGINE,
    PROXY_EXIT,
    PROXY_MODEL,
    PROXY_MODEL_FILE,
    PROXY_RENDERED,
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
# node, a scheme honk does not dial.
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


@pytest.fixture
def proxy_restored(proxy: Online) -> Iterator[Online]:
    """Restore the test model after a test alters it."""
    yield proxy
    proxy_start(proxy.router)


@pytest.fixture
def subscribed(proxy: Online, trusted_ca: Online) -> Iterator[Online]:
    """Offer the subscription, and run honk with the model naming it.

    Nothing is fetched yet: honk's proxy group has no node. The test
    model comes back after the test.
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


def _through_node(online: Online) -> bool:
    """Return whether the proxied target sees the node's address.

    False while honk drops the connection: its proxy group has no node
    yet.
    """
    try:
        seen = online.client().probe("tcp", PROXIED_TARGET[0])
    except subprocess.CalledProcessError:
        return False
    return seen["address"] == PROXY[0]


def _proxied(online: Online) -> None:
    """Wait until the proxied target is reached through the node.

    honk takes a reload's configuration once it has read it.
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
    assert f"'{NODE}': 'socks5://" in online.router.run(f"cat {PROXY_RENDERED}")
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
    rendered = router.run(f"sha256sum {PROXY_RENDERED}")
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
    assert router.run(f"sha256sum {PROXY_RENDERED}") == rendered
    assert _through_node(online)


@spec(
    CAPABILITY,
    "Nodes a backend cannot dial left out, named",
    "A subscription with a node honk does not dial",
)
def test_a_node_honk_does_not_dial_is_named(subscribed: Online) -> None:
    online = subscribed
    said = _update(online)
    assert "left out" in said, said
    assert UNDIALABLE in said, said
    rendered = online.router.run(f"cat {PROXY_RENDERED}")
    assert UNDIALABLE not in rendered
    assert NODE in rendered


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
    rendered = router.run(f"sha256sum {PROXY_RENDERED}")
    said = router.run(
        f"umask 077 && printf %s {shlex.quote(UNKNOWN_KEY_MODEL)} >{PROXY_MODEL_FILE}"
        f" && {PROXY_ENGINE} render 2>&1; echo status=$?"
    )
    assert said.endswith("status=1"), said
    assert f"{PROXY_MODEL_FILE} is no part of a model" in said, said
    assert f"unknown field `{UNKNOWN_KEY}`" in said, said
    assert router.run(f"sha256sum {PROXY_RENDERED}") == rendered


@spec(
    CAPABILITY,
    "The backend's configuration rendered from the model",
    "A model that does not render",
)
def test_a_model_that_does_not_render_leaves_the_last(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    rendered = router.run(f"sha256sum {PROXY_RENDERED}")
    running = proxy_pid(router)
    router.run(
        f"umask 077 && printf %s {shlex.quote(REFUSED_MODEL)} >{PROXY_MODEL_FILE}"
        " && /etc/init.d/honk restart"
    )
    wait_proxy(router, replacing=running)
    assert router.run(f"sha256sum {PROXY_RENDERED}") == rendered
    assert router.has_logged("the proxy's model does not render", by="honk")
    assert router.has_logged(f'"{MISSING_GROUP}" is no group', by="orbyt-proxy")
    assert online.client().probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
