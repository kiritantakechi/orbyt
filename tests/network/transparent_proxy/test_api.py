"""network/transparent-proxy: the API of each backend, and its web UI.

honk's native API and sing-box's own answer the LAN alone, with the
model's token, and take a page's calls under a host the model allows.
"""

import json
from http import HTTPStatus
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.sandbox.netprobe import PORT
from orbyt_tests.sandbox.topology import DIRECT_TARGET
from orbyt_tests.services import app
from orbyt_tests.services.honk import HONK
from orbyt_tests.services.proxy import (
    EACH_BACKEND,
    PROXY_MODEL,
    honk_start_raw,
    proxy_rendered,
    proxy_start,
)
from orbyt_tests.services.proxy_api import (
    GRPC_OK,
    GRPC_UNAUTHENTICATED,
    NO_ANSWER,
    PROXIED_HOST,
    PROXIED_ORIGIN,
    PROXY_API,
    PROXY_API_PORT,
    SING_BOX_API,
    proxy_api,
    sing_box_api,
)
from orbyt_tests.services.sing_box import SING_BOX

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online

pytestmark = EACH_BACKEND

CAPABILITY = "network/transparent-proxy"
# A request of the native API that needs a credential.
NATIVE_API_REQUEST = "/api/v1/dns/cache?name=example.net"


@pytest.fixture
def proxy_api_on(proxy_restored: Online) -> Online:
    """Run the backend with its API in token mode, as config-push."""
    proxy_start(proxy_restored.router, PROXY_MODEL + PROXY_API)
    return proxy_restored


@HONK.alone
@spec(
    CAPABILITY,
    "Web UI through the native API in token mode",
    "Native API enabled with a token",
)
def test_the_native_api_answers_the_lan_with_its_token(proxy_api_on: Online) -> None:
    lan = (proxy_api_on.client(), proxy_api_on.router.address)
    status, page = proxy_api(*lan, HONK.web_ui)
    assert status == HTTPStatus.OK, page
    assert page.lower().startswith("<!doctype html>"), page[:200]
    assert proxy_api(*lan, NATIVE_API_REQUEST)[0] == HTTPStatus.OK
    assert proxy_api(*lan, NATIVE_API_REQUEST, token=None)[0] == HTTPStatus.UNAUTHORIZED


@HONK.alone
@spec(
    CAPABILITY,
    "Web UI through the native API in token mode",
    "Password login in the configuration",
)
def test_the_firmware_keeps_the_native_api_in_token_mode(
    proxy_restored: Online,
) -> None:
    router = proxy_restored.router
    # Written on the router, with no model: password login, anonymous
    # loopback and configuration writes beside the token, which the
    # model has no key for. honk refuses password login beside a token,
    # and anonymous loopback beside password login: it runs, with the
    # token alone, because the firmware's settings turn all three off.
    config = proxy_rendered(router, PROXY_MODEL + PROXY_API).replace(
        "        enabled: true\n",
        "        enabled: true\n"
        "        password_auth: true\n"
        "        allow_anonymous_loopback: true\n"
        "        config_write: true\n",
        1,
    )
    assert "password_auth" in config, config
    honk_start_raw(router, config)
    lan = (proxy_restored.client(), router.address)
    assert proxy_api(*lan, NATIVE_API_REQUEST)[0] == HTTPStatus.OK
    assert proxy_api(*lan, NATIVE_API_REQUEST, token=None)[0] == HTTPStatus.UNAUTHORIZED
    status, body = proxy_api(*lan, "/api/v1/capabilities")
    assert status == HTTPStatus.OK, body
    assert json.loads(body)["resources"]["config"]["writable"] is False


# A page of a site the model does not allow.
OTHER_ORIGIN = "https://other.example"


def _called_from_a_page(
    online: Online, path: str, origin: str, *options: str
) -> tuple[int, str]:
    """Call the backend's API as a TLS proxy forwards a page's call.

    The proxy serves the API under the model's allowed host, which it
    keeps as the Host; the page is at ``origin``. ``options`` are
    curl's. Return what ``proxy_api`` does.
    """
    return proxy_api(
        online.client(),
        online.router.address,
        path,
        options=("-H", f"Host: {PROXIED_HOST}", "-H", f"Origin: {origin}", *options),
    )


@HONK.alone
@spec(
    CAPABILITY,
    "Web UI through the native API in token mode",
    "A page under an allowed host",
)
def test_the_native_api_takes_calls_from_a_page_under_an_allowed_host(
    proxy_api_on: Online,
) -> None:
    allowed = _called_from_a_page(proxy_api_on, NATIVE_API_REQUEST, PROXIED_ORIGIN)
    assert allowed[0] == HTTPStatus.OK, allowed
    other = _called_from_a_page(proxy_api_on, NATIVE_API_REQUEST, OTHER_ORIGIN)
    assert other[0] == HTTPStatus.FORBIDDEN, other


def _api_answers_the_lan_alone(online: Online, path: str) -> None:
    """Check that the backend's API answers ``path`` to the LAN alone.

    The WAN and the container bridge get no answer.
    """
    # The LAN gets an answer: the API listens.
    assert proxy_api(online.client(), online.router.address, path)[0] == HTTPStatus.OK
    # The internet reaches the router's WAN address, but not the API
    # there.
    online.network["inet"].run("ping", "-c", "1", "-W", "5", online.wan_address)
    assert proxy_api(online.network["inet"], online.wan_address, path)[0] == NO_ANSWER
    # The container reaches the internet through its gateway (the probe
    # server answers as it connects), but not the API on it. The
    # firmware's busybox, the container's, has an nc without -w: the
    # router bounds each try.
    container = f"timeout 20 podman exec {app.CONTAINER} nc"
    assert (
        online.router.returncode(f"{container} {DIRECT_TARGET[0]} {PORT} </dev/null")
        == 0
    )
    assert (
        online.router.returncode(
            f"{container} {app.GATEWAY} {PROXY_API_PORT} </dev/null"
        )
        != 0
    )


@HONK.alone
@spec(
    CAPABILITY,
    "Web UI through the native API in token mode",
    "Native API from outside the LAN",
)
def test_the_native_api_answers_nothing_outside_the_lan(
    proxy_api_on: Online, app_pod: Online
) -> None:
    del app_pod  # a container on the container bridge
    _api_answers_the_lan_alone(proxy_api_on, "/api")


@SING_BOX.alone
@spec(CAPABILITY, "sing-box's API in token mode", "API enabled with a token")
def test_sing_box_s_api_answers_the_lan_with_its_token(proxy_api_on: Online) -> None:
    lan = (proxy_api_on.client(), proxy_api_on.router.address)
    status, version = sing_box_api(*lan, "GetVersion")
    assert status == GRPC_OK, version
    assert SING_BOX.release.encode() in version, version
    assert sing_box_api(*lan, "GetVersion", token=None)[0] == GRPC_UNAUTHENTICATED


# The sing-box dashboard's directory, and what sing-box logs when it
# serves files it did not download (sing-box-backend D10).
DASHBOARD = "/usr/share/sing-box-dashboard"
DASHBOARD_AS_IT_IS = f"dashboard: serving user-provided files at {DASHBOARD}"


@SING_BOX.alone
@spec(CAPABILITY, "sing-box's API in token mode", "The dashboard from the firmware")
def test_sing_box_serves_the_firmware_s_dashboard(proxy_api_on: Online) -> None:
    router = proxy_api_on.router
    lan = (proxy_api_on.client(), router.address)
    # The page needs no token; the API it calls does.
    status, page = proxy_api(*lan, SING_BOX.web_ui, token=None)
    assert status == HTTPStatus.OK, page
    assert page.strip() == router.run(f"cat {DASHBOARD}/index.html").strip()
    log = router.run("logread")
    assert DASHBOARD_AS_IT_IS in log
    assert "updating dashboard" not in log


# A browser's question before a page's call of sing-box's API: may the
# page's origin call it with the API's token?
PREFLIGHT = (
    *("-i", "-X", "OPTIONS"),
    *("-H", "Access-Control-Request-Method: POST"),
    *("-H", "Access-Control-Request-Headers: authorization, content-type"),
)


@SING_BOX.alone
@spec(CAPABILITY, "sing-box's API in token mode", "A page under an allowed host")
def test_sing_box_s_api_takes_calls_from_a_page_under_an_allowed_host(
    proxy_api_on: Online,
) -> None:
    path = f"/{SING_BOX_API}/GetVersion"
    allowed = _called_from_a_page(proxy_api_on, path, PROXIED_ORIGIN, *PREFLIGHT)[1]
    assert f"access-control-allow-origin: {PROXIED_ORIGIN}" in allowed.lower(), allowed
    other = _called_from_a_page(proxy_api_on, path, OTHER_ORIGIN, *PREFLIGHT)[1]
    assert "access-control-allow-origin" not in other.lower(), other


@SING_BOX.alone
@spec(CAPABILITY, "sing-box's API in token mode", "API from outside the LAN")
def test_sing_box_s_api_answers_nothing_outside_the_lan(
    proxy_api_on: Online, app_pod: Online
) -> None:
    del app_pod  # a container on the container bridge
    _api_answers_the_lan_alone(proxy_api_on, SING_BOX.web_ui)
