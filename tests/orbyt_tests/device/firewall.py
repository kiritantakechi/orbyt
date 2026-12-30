"""The router's firewall, fw4, when its ruleset fails to load."""

from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator

    from orbyt_tests.device.router import Router

# A file that fw4 includes in its table, with a line that nft refuses.
REFUSED = "/etc/nftables.d/refused.nft"


@contextmanager
def ruleset_refused(router: Router) -> Generator[None]:
    """Have the firewall start on a ruleset that nft refuses.

    A restart would keep the ruleset before it. A stop unloads that one,
    so the firewall starts as at a boot.
    """
    router.run(
        f"echo refused >{REFUSED}; /etc/init.d/firewall stop;"
        " /etc/init.d/firewall start || true"
    )
    try:
        yield
    finally:
        router.run(f"rm {REFUSED} && /etc/init.d/firewall restart")
