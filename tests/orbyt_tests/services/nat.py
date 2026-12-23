"""The router's NAT, einat, as its package builds and configures it."""

import re

from orbyt_tests.model.repository import feed_variable

# The einat release the package pins.
NAT_RELEASE = feed_variable("net/einat", "PKG_VERSION")
# einat's public ports (its UCI default).
EINAT_PORTS = range(20000, 30000)
# The fw4 rules einat's instance brings (feed/net/einat/files/init): its
# nat rule (no masquerade) and its rule (accept what it translated
# back). They come with a firewall reload, after its programs are
# attached; fw4 names them after the instance, "ubus:einat[instance1]
# nat 0".
EINAT_RULE = re.compile(r"ubus:einat\[\w+\] (nat|rule) \d+")
