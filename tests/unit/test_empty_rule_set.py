"""The rule-set a remote one starts from until it is fetched.

(feed/net/sing-box/Makefile, which writes it)
"""

import re
import zlib

from orbyt_tests.model.repository import FEED_DIR

MAKEFILE = FEED_DIR / "net" / "sing-box" / "Makefile"


def test_the_empty_rule_set_is_one_without_a_rule() -> None:
    written = re.search(
        r"printf '(.+)' >\S+/empty\.srs$",
        MAKEFILE.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert written is not None
    content = written[1].encode("ascii").decode("unicode_escape").encode("latin-1")
    # sing-box's binary form (common/srs): its magic, its version, then,
    # compressed, the count of the rules.
    assert content[:4] == b"SRS\x01"
    assert zlib.decompress(content[4:]) == b"\x00"
