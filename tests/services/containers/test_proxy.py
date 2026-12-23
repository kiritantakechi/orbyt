"""services/containers: the Pods behind the proxy, by backend."""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.sandbox.topology import DIRECT_TARGET, PROXIED_TARGET, PROXY
from orbyt_tests.services import app
from orbyt_tests.services.hooks import hooks
from orbyt_tests.services.proxy import BACKEND, EACH_BACKEND, proxy_restart

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "services/containers"


@pytest.fixture(scope="module")
def pod(app_pod: Online, proxy: Online) -> Online:
    """Return the router with the app Pod running, then the proxy on."""
    del proxy  # started second
    return app_pod


@spec(
    CAPABILITY,
    "Containers behind the transparent proxy",
    "Container reaches a proxied target",
)
def test_container_reaches_a_proxied_target(pod: Online) -> None:
    router = pod.router
    assert hooks(router, "podman0") == BACKEND.lan_bridge
    assert app.probe(router, PROXIED_TARGET[0])["address"] == PROXY[0]
    assert app.probe(router, DIRECT_TARGET[0])["address"] == pod.wan_address


def _netns(router: Router) -> str:
    """Return where podman registered the app container's netns."""
    return router.run(
        f"podman inspect --format '{{{{.NetworkSettings.SandboxKey}}}}' {app.CONTAINER}"
    )


@spec(
    CAPABILITY,
    "Containers behind the transparent proxy",
    "The proxy restarts beside the Pods",
)
def test_the_proxy_restarts_beside_the_pods(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    # Registered before the proxy started (the module's fixtures start
    # it second).
    before = _netns(router)
    proxy_restart(router)
    assert router.returncode(f"test -e {before}") == 0, router.run("ls -la /run/netns")
    # A restarted Pod registers its next one while the proxy runs.
    router.run(f"podman pod restart {app.POD}", timeout=app.START_TIMEOUT)
    app.wait_running(router)
    during = _netns(router)
    proxy_restart(router)
    assert router.returncode(f"test -e {during}") == 0, router.run("ls -la /run/netns")
