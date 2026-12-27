"""The VPNs' helpers: what of a ruleset is tailscaled's."""

from orbyt_tests.services.vpn import tailscale_tables

# As nft lists a ruleset, indented by tabs: fw4's table with a set and a
# chain, tailscaled's with its chains, a warning before it, and with its
# connection marks, and one more after them.
RULESET = """\
table inet fw4 {
    set wan_devices {
        type ifname
    }

    chain forward {
        type filter hook forward priority filter; policy drop;
        meta mark & 0x00020000 == 0x00020000 accept
    }
}
# Warning: table ip filter is managed by iptables-nft, do not touch!
table ip filter {
    chain FORWARD {
        type filter hook forward priority filter; policy accept;
        counter packets 0 bytes 0 jump ts-forward
    }

    chain ts-forward {
        iifname "tailscale0*" meta mark set meta mark & 0xffff00ff | 0x00000400
    }
}
table ip mangle {
    chain OUTPUT {
        type filter hook output priority mangle; policy accept;
    }
}
table inet other {
    chain input {
        jump ts-input
    }
}
""".replace("    ", "\t")


def test_tailscaled_s_tables_are_told_from_the_others() -> None:
    tables = tailscale_tables(RULESET)
    assert list(tables) == ["table ip filter", "table ip mangle"]
    rules = tables["table ip filter"]
    assert "0x00000400" in rules
    # The table's own rules alone.
    assert "0x00020000" not in rules
    assert "jump ts-input" not in rules
