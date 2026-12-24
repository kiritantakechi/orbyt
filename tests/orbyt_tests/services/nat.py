"""The router's NAT, einat, as its package builds and configures it."""

import re

from orbyt_tests.model.repository import feed_variable

# The einat release the package pins.
NAT_RELEASE = feed_variable("net/einat", "PKG_VERSION")
# einat's public ports (its UCI default).
EINAT_PORTS = range(20000, 30000)
# The fw4 rule einat's instance brings (feed/net/einat/files/init):
# accept what it translated back. It comes with a firewall reload, after
# its programs are attached; fw4 names it after the instance,
# "ubus:einat[instance1] rule 0".
EINAT_RULE = re.compile(r"ubus:einat\[\w+\] rule \d+")
# The table einat-start keeps while einat runs: what leaves by einat's
# device skips the masquerade.
EINAT_TABLE = "ip einat"
