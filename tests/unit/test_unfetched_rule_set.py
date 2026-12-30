"""The rule-set a remote one starts from until it is fetched.

(feed/net/sing-box/Makefile, which writes it)
"""

import re
import zlib

from orbyt_tests.model.repository import FEED_DIR

MAKEFILE = FEED_DIR / "net" / "sing-box" / "Makefile"
# A name in the domain that resolves nowhere (RFC 6761), as sing-box's
# matcher holds it: from its end.
NAME = "list.invalid"


def test_the_unfetched_rule_set_has_a_rule_that_matches_nothing() -> None:
    written = re.search(
        r"printf '(.+)' \\\n\s+>\S+/unfetched\.srs$",
        MAKEFILE.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert written is not None
    content = written[1].encode("ascii").decode("unicode_escape").encode("latin-1")
    # sing-box's binary form (common/srs): its magic, its version, then,
    # compressed, the count of the rules and the rules.
    assert content[:4] == b"SRS\x01"
    count, *rules = zlib.decompress(content[4:])
    assert count == 1
    assert NAME[::-1].encode() in bytes(rules)
