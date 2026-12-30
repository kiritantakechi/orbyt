"""network/proxy-engine: the proxy's model, its subscriptions and nodes.

The engine, orbyt-proxy, reads the test model, in one file or several,
and refuses one it cannot take. It fetches a subscription
(``services.subscription``) and renders the backend's configuration
(proxy.BACKEND) from the model with the subscription's nodes.
``orbyt-proxy use`` switches the proxy from the backend under test to
the other and back.
"""

import json
import re
import shlex
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from orbyt_tests import spec
from orbyt_tests.model.data import read_toml
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR
from orbyt_tests.sandbox import subscriptions
from orbyt_tests.sandbox.internet import RELEASES
from orbyt_tests.sandbox.topology import (
    DIRECT_TARGET,
    LANDING,
    PROXIED_TARGET,
    PROXY,
)
from orbyt_tests.services.honk import HONK
from orbyt_tests.services.proxy import (
    BACKEND,
    EACH_BACKEND,
    MISSING_GROUP,
    OTHER,
    PROXIED,
    PROXY_ENGINE,
    PROXY_EXIT,
    PROXY_LANDING,
    PROXY_MODEL,
    PROXY_MODEL_DIR,
    PROXY_MODEL_FILE,
    PROXY_SELECTION,
    PROXY_TIMEOUT,
    REFUSED_MODEL,
    SHIPPED_MODEL_DIR,
    proxy_model,
    proxy_pid,
    proxy_refused,
    proxy_rendered,
    proxy_start,
    proxy_update,
    proxy_use,
    wait_proxy,
)
from orbyt_tests.services.proxy_api import PROXY_API
from orbyt_tests.services.subscription import (
    NODE,
    SUBSCRIPTION,
    SUBSCRIPTION_CACHE,
    UNDIALABLE,
)
from orbyt_tests.services.targets import is_proxied, wait_proxied

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "network/proxy-engine"
# The engine's hourly update.
HOURLY_UPDATE = f"17 * * * * {PROXY_ENGINE} --syslog update"
# What the backend runs with, its checksums: the directory its service
# makes. The lock procd's part of an init script takes for each of its
# commands.
RUNNING_FILES = f"find /var/run/{BACKEND.name} -type f -exec sha256sum {{}} + | sort"
SERVICE_LOCK = f"/var/lock/procd_{BACKEND.name}.lock"
# A key the model does not know, in its table of general settings.
UNKNOWN_KEY = "lan_interface"
UNKNOWN_KEY_MODEL = PROXY_MODEL.replace(
    "[general]\n", f'[general]\n{UNKNOWN_KEY} = "br-lan"\n', 1
)
# The test model with another log level.
CHANGED_MODEL = PROXY_MODEL.replace('"debug"', '"info"', 1)
# Settings the backends must each be told in a way of their own: tests
# further apart than sing-box keeps a group tested, a DNS server whose
# host has to be resolved, and a group that no node is left for, to
# which the rules send a target that would go through the proxy
# otherwise.
EDGE_MODEL = (
    proxy_model(fallback="proxy").replace('"10m"', '"1h"', 1)
    + f"""
[[dns.server]]
name = "named"
address = "tls://{RELEASES[0]}"

[[group]]
name = "empty"
policy = "urltest"
nodes = [{{ name = "^no-such-node$" }}]
fallback = "direct"

[[route.rule]]
ip = ["{DIRECT_TARGET[0]}"]
to = "empty"
"""
)
# A group of the exit, on the way to the nodes of the groups that name
# it, and the test model with its traffic behind it: on the node that
# takes connections from the exit alone.
FRONT = """
[[group]]
name = "front"
nodes = [{ name = "^exit$" }]
"""
CHAINED_MODEL = (
    proxy_model(nodes=(PROXY_EXIT, PROXY_LANDING)).replace(
        "nodes = [{}]", 'nodes = [{ name = "^landing$" }]\nvia = "front"', 1
    )
    + FRONT
)
# The outbounds of sing-box's that dial no node: its groups, direct and
# block.
SING_BOX_NOT_NODES = frozenset({"selector", "urltest", "direct", "block"})
# The links the engine's unit tests render, and why a backend leaves the
# node of one out.
LINKS_FILE = REPO_DIR / "crates/orbyt-proxy/src/testing/links.toml"


class _Link(BaseModel):
    """A share link, and each backend's reason to leave its node out."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    link: str
    honk: str | None = None
    sing_box: str | None = Field(default=None, alias="sing-box")

    @property
    def is_dialed(self) -> bool:
        """Return whether the backend under test dials the node."""
        return (self.honk if BACKEND is HONK else self.sing_box) is None


def _dialed(rendered: str) -> set[str]:
    """Return the nodes the backend dials as ``rendered``, by name."""
    if BACKEND is HONK:
        return set(re.findall(r"^\s*'([^']+)': '[a-z0-9]+://", rendered, re.MULTILINE))
    return {
        outbound["tag"]
        for outbound in json.loads(rendered)["outbounds"]
        if outbound["type"] not in SING_BOX_NOT_NODES
    }


@spec(CAPABILITY, "Subscriptions fetched direct", "A subscription at a proxied address")
def test_a_subscription_is_fetched_direct(subscribed: Online) -> None:
    online = subscribed
    root = online.network.layout.releases
    assert RELEASES[1] in PROXIED
    said = proxy_update(online.router)
    # From the router's WAN address, not the proxy node's, though the
    # rules send the stand-in's address through the proxy.
    assert subscriptions.fetched_from(root, SUBSCRIPTION) == [online.wan_address], said
    assert NODE in _dialed(online.router.run(f"cat {BACKEND.rendered}")), said
    wait_proxied(online)


@spec(CAPABILITY, "Subscriptions fetched when due", "An update within the interval")
def test_a_subscription_is_fetched_once_an_interval(subscribed: Online) -> None:
    online = subscribed
    root = online.network.layout.releases
    proxy_update(online.router)
    proxy_update(online.router)
    assert len(subscriptions.fetched_from(root, SUBSCRIPTION)) == 1
    # The update runs every hour, from root's crontab.
    assert HOURLY_UPDATE in online.router.run("cat /etc/crontabs/root").splitlines()


@spec(CAPABILITY, "Subscriptions fetched when due", "The WAN comes up")
def test_a_subscription_is_fetched_once_the_wan_is_up(subscribed: Online) -> None:
    online = subscribed
    root = online.network.layout.releases
    assert not subscriptions.fetched_from(root, SUBSCRIPTION)
    online.redial()
    wait_proxied(online)
    assert subscriptions.fetched_from(root, SUBSCRIPTION) == [online.wan_address]


@spec(
    CAPABILITY,
    "Subscriptions fetched when due",
    "An update after a reload that did not come",
)
def test_an_update_hands_over_what_was_rendered(proxy_restored: Online) -> None:
    router = proxy_restored.router
    running = router.run(RUNNING_FILES)
    router.run(
        f"umask 077 && printf %s {shlex.quote(CHANGED_MODEL)} >{PROXY_MODEL_FILE}"
        f" && {PROXY_ENGINE} render"
    )
    assert router.run(RUNNING_FILES) == running
    said = proxy_update(router)
    assert router.run(RUNNING_FILES) != running, said


@spec(CAPABILITY, "A failed fetch keeps the last good copy", "A subscription gone")
def test_a_failed_fetch_keeps_the_nodes(subscribed: Online) -> None:
    online = subscribed
    router = online.router
    proxy_update(online.router)
    wait_proxied(online)
    rendered = router.run(f"sha256sum {BACKEND.rendered}")
    subscriptions.withdraw(online.network.layout.releases, SUBSCRIPTION)
    said = router.run(f"{PROXY_ENGINE} fetch --all 2>&1; echo status=$?")
    assert said.endswith("status=1"), said
    assert "HTTP status 404" in said, said
    assert "its last good copy stays" in said, said
    # The copy holds the provider's credentials for its nodes: root's
    # alone, in a directory of root's alone.
    copy = f"{SUBSCRIPTION_CACHE}/{SUBSCRIPTION}.links"
    assert router.listed(copy) == ("-rw-------", "0", "0")
    assert router.run(f"ls -ldn {SUBSCRIPTION_CACHE}").split()[:1] == ["drwx------"]
    proxy_update(online.router)
    assert router.run(f"sha256sum {BACKEND.rendered}") == rendered
    assert is_proxied(online)


@spec(
    CAPABILITY,
    "Nodes the backend cannot dial left out, named",
    "A subscription with a node the backend does not dial",
)
def test_a_node_the_backend_does_not_dial_is_named(subscribed: Online) -> None:
    online = subscribed
    said = proxy_update(online.router)
    assert "left out" in said, said
    assert UNDIALABLE in said, said
    rendered = online.router.run(f"cat {BACKEND.rendered}")
    assert UNDIALABLE not in rendered
    assert _dialed(rendered) == {NODE}


@spec(
    CAPABILITY,
    "Nodes the backend cannot dial left out, named",
    "Every node of a list at once",
)
def test_every_node_the_engine_dials_passes_the_check(proxy: Online) -> None:
    links = [
        entry.link for entry in read_toml(LINKS_FILE, "link", _Link) if entry.is_dialed
    ]
    rendered = proxy_rendered(proxy.router, proxy_model(nodes=links))
    # honk has one node for links that differ in their names alone.
    dialed = _dialed(rendered)
    assert dialed
    assert dialed <= {link.rpartition("#")[2] for link in links}


@spec(CAPABILITY, "Nodes dialed through a group", "Every node of a list on the way")
def test_every_node_the_engine_chains_passes_the_check(proxy: Online) -> None:
    links = [entry.link for entry in read_toml(LINKS_FILE, "link", _Link)]
    model = proxy_model(nodes=(PROXY_EXIT, *links)).replace(
        "nodes = [{}]", 'nodes = [{}]\nvia = "front"', 1
    )
    assert " via front" in proxy_rendered(proxy.router, model + FRONT)


@spec(CAPABILITY, "Nodes dialed through a group", "A node behind another")
def test_a_node_is_dialed_through_another(proxy_restored: Online) -> None:
    online = proxy_restored
    proxy_start(online.router, CHAINED_MODEL)
    # The target sees the group's node, which refuses whoever is not the
    # node on the way: the router too, had it dialed the node itself.
    wait_proxied(online, LANDING)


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
    said = proxy_refused(proxy.router, twice)
    assert "general.log_level is set again in" in said, said
    assert "30-again.toml" in said, said


@spec(CAPABILITY, "One model for the proxy", "An entry in two files")
def test_an_entry_in_two_files_is_one(proxy: Online) -> None:
    # The group in one file, its way in another that names it.
    model = CHAINED_MODEL.replace('\nvia = "front"', "", 1)
    way = '[[group]]\nname = "proxy"\nvia = "front"\n'
    whole = proxy_rendered(proxy.router, CHAINED_MODEL)
    assert proxy_rendered(proxy.router, {"a.toml": model, "b.toml": way}) == whole
    # A value that none of them sets is refused, naming its entry.
    said = proxy_refused(
        proxy.router, {"a.toml": model, "b.toml": '[[subscription]]\nname = "a"\n'}
    )
    assert 'subscription "a": url: missing' in said, said


@spec(CAPABILITY, "The firmware's model", "A router without a model")
def test_the_firmware_s_model_stands_in_for_none(proxy_restored: Online) -> None:
    router = proxy_restored.router
    # The image holds none where the administrator's goes, so that an
    # upgrade adds no file to it.
    assert router.run(f"ls -A /rom{PROXY_MODEL_DIR}") == ""
    router.run(f"rm {PROXY_MODEL_DIR}/*.toml && {PROXY_ENGINE} render")
    shipped = router.run(f"cat {BACKEND.rendered}")
    router.run(f"{PROXY_ENGINE} --model {SHIPPED_MODEL_DIR} render")
    assert router.run(f"cat {BACKEND.rendered}") == shipped
    assert _dialed(shipped) == set()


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


@spec(CAPABILITY, "One model for the proxy", "A model at the edges of what it may say")
def test_a_model_at_the_edges_starts(proxy_restored: Online) -> None:
    online = proxy_restored
    proxy_start(online.router, EDGE_MODEL)
    wait_proxied(online)
    direct = online.client().probe("tcp", DIRECT_TARGET[0])
    assert direct["address"] == online.wan_address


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


@spec(CAPABILITY, "One run of the engine at a time", "A reload while an update runs")
def test_a_reload_goes_on_during_an_update(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    running = router.run(RUNNING_FILES)
    router.run(
        f"umask 077 && printf %s {shlex.quote(CHANGED_MODEL)} >{PROXY_MODEL_FILE}"
    )
    # The service is locked from before the update's check of the new
    # configuration to the end of the reload, which inherits the lock.
    said = router.run(
        f"exec 1000>{SERVICE_LOCK} && flock 1000 || exit"
        f"; {PROXY_ENGINE} update 2>&1 1000>&- &"
        f" until pgrep -f '{BACKEND.service} check [/]' >/dev/null; do sleep 1; done"
        f"; {BACKEND.service} reload 2>&1 && exec 1000>&- && wait $!",
        timeout=PROXY_TIMEOUT,
    )
    assert router.run(RUNNING_FILES) != running, said
    directory, _, name = BACKEND.rendered.rpartition("/")
    assert router.run(f"ls -A {directory}") == name, said
    wait_proxied(online)


@spec(CAPABILITY, "One backend at a time", "Switch the backend")
def test_switching_the_backend_moves_the_proxy(proxy_restored: Online) -> None:
    online = proxy_restored
    router = online.router
    running = proxy_pid(router)
    said = proxy_use(online.router, OTHER.name)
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
        wait_proxied(online)
        # A backend not selected refuses to start, saying why.
        router.run(f"{BACKEND.service} start")
        assert router.has_logged(
            f"the proxy's backend is {OTHER.name}: {BACKEND.name} does not start",
            by=BACKEND.name,
        )
        assert not proxy_pid(router)
    finally:
        said = proxy_use(online.router, BACKEND.name)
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


@spec(CAPABILITY, "One backend at a time", "Switch to the selected backend")
def test_a_switch_finishes_the_one_before(proxy: Online) -> None:
    router = proxy.router
    running = proxy_pid(router)
    # Simulate an interrupted switch that left the inactive backend
    # enabled for boot.
    router.run(f"{OTHER.service} enable")
    try:
        said = proxy_use(router, BACKEND.name)
        assert router.returncode(f"{OTHER.service} enabled") != 0, said
        assert router.returncode(f"{BACKEND.service} enabled") == 0, said
        assert proxy_pid(router) == running, said
    finally:
        router.run(f"{OTHER.service} disable")
