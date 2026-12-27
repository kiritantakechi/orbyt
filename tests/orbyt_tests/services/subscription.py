"""The proxy's subscription in the tests.

The emulated internet's HTTPS stand-in serves it
(``sandbox.subscriptions``) from an address the test model sends through
the proxy: the socks5 exit, under the provider's name for it, and a node
neither backend dials.
"""

from typing import TYPE_CHECKING

from orbyt_tests.sandbox import subscriptions
from orbyt_tests.sandbox.internet import RELEASES
from orbyt_tests.sandbox.topology import PROXY, PROXY_PORT
from orbyt_tests.services.proxy import proxy_model, proxy_start

if TYPE_CHECKING:
    from orbyt_tests.services.online import Online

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
# Test proxy model populated exclusively from the remote subscription.
SUBSCRIBED_MODEL = proxy_model(
    nodes=(), subscriptions=frozendict({SUBSCRIPTION: SUBSCRIPTION_URL})
)
# The engine's copies of the subscriptions.
SUBSCRIPTION_CACHE = "/etc/orbyt-proxy-cache"


def subscribe(online: Online) -> None:
    """Offer the subscription; run the backend with the model naming it.

    Nothing is fetched yet: the backend's proxy group has no node. The
    router must trust the emulated internet.
    """
    subscriptions.offer(online.network.layout.releases, SUBSCRIPTION, LINKS)
    online.router.run(f"rm -rf {SUBSCRIPTION_CACHE}")
    proxy_start(online.router, SUBSCRIBED_MODEL)


def unsubscribe(online: Online) -> None:
    """Withdraw the subscription; put the test model back."""
    subscriptions.withdraw(online.network.layout.releases, SUBSCRIPTION)
    online.router.run(f"rm -rf {SUBSCRIPTION_CACHE}")
    proxy_start(online.router)
