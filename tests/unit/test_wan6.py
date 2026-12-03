"""The wait for wan6 to settle (orbyt_tests.services.datapath).

odhcp6c starts its DHCPv6 exchange over when the ISP's advertisement
comes after the delegation, and reports an address of the advertised
prefix first when it is bound again.
"""

import pytest

from orbyt_tests.sandbox.isp import DELEGATED_PREFIX
from orbyt_tests.services.datapath import wan6_settled

DELEGATED = {"address": str(DELEGATED_PREFIX.network_address), "mask": 56}
# odhcp6c's address in the ISP's WAN prefix, and one outside it.
ADVERTISED = {"address": "2001:db8:0:1:88c9:3c10:40c3:957c", "mask": 64}
ELSEWHERE = {"address": "2001:db8:5::1", "mask": 64}


@pytest.mark.parametrize("addresses", [[ADVERTISED], [ELSEWHERE, ADVERTISED]])
def test_wan6_settles_with_the_delegation_and_an_advertised_address(
    addresses: list[dict[str, object]],
) -> None:
    assert wan6_settled({"ipv6-prefix": [DELEGATED], "ipv6-address": addresses})


@pytest.mark.parametrize(
    "status",
    [
        # Bound before the advertisement came.
        {"ipv6-prefix": [DELEGATED], "ipv6-address": []},
        {"ipv6-prefix": [DELEGATED], "ipv6-address": [ELSEWHERE]},
        # The advertisement taken, the delegation not yet.
        {"ipv6-prefix": [], "ipv6-address": [ADVERTISED]},
    ],
    ids=["no-address", "address-elsewhere", "no-delegation"],
)
def test_wan6_has_not_settled_without_both(status: dict[str, object]) -> None:
    assert not wan6_settled(status)
