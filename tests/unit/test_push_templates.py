"""The uci batch a push makes of a template.

(orbyt_tests.services.config, and the services that write theirs)

The harness fills a template as scripts/config-push.sh does, so that a
test may write a service's configuration without a push.
"""

from typing import TYPE_CHECKING

import pytest

from orbyt_tests.services import certs, config, ddns, tunnel

if TYPE_CHECKING:
    from collections.abc import Callable

TEMPLATE = """\
# A comment, which goes, as the blank line after it does.

set example.one.user='@account.user@'
set example.one.password='@account.password@'
# Another comment.
set example.one.enabled='0'
"""


def test_secrets_are_filled_in_and_comments_go() -> None:
    secrets = {"account.user": "operator", "account.password": "s3cret"}
    assert config.batch(TEMPLATE, secrets).splitlines() == [
        "set example.one.user='operator'",
        "set example.one.password='s3cret'",
        "set example.one.enabled='0'",
    ]


def test_indented_comments_and_lines_of_spaces_go() -> None:
    template = "  # an indented comment\n   \nset example.one.enabled='0'\n"
    assert config.batch(template, {}) == "set example.one.enabled='0'"


def test_a_secret_is_quoted_for_uci() -> None:
    made = config.batch(TEMPLATE, {"account.user": "it's", "account.password": "p"})
    assert made.splitlines()[0] == "set example.one.user='it'\\''s'"


def test_a_placeholder_with_no_secret_fails() -> None:
    with pytest.raises(LookupError, match=r"no secret account\.password"):
        config.batch(TEMPLATE, {"account.user": "operator"})


def test_more_lines_follow_the_template_s_treated_alike() -> None:
    more = ("# a note", "set example.two.password='@account.password@'")
    secrets = {"account.user": "operator", "account.password": "s3cret"}
    made = config.batch(TEMPLATE, secrets, *more)
    assert made.splitlines()[-2:] == [
        "set example.one.enabled='0'",
        "set example.two.password='s3cret'",
    ]


@pytest.mark.parametrize(
    ("batch", "secret", "package"),
    [
        (ddns.batch, ddns.TOKEN, ddns.SERVICE),
        (certs.batch, ddns.TOKEN, certs.SERVICE),
        (tunnel.batch, tunnel.TOKEN, tunnel.SERVICE),
    ],
)
def test_a_service_s_batch_is_its_template_named_and_on(
    batch: Callable[[str], str], secret: str, package: str
) -> None:
    lines = batch(secret).splitlines()
    # Each line is a uci command on the service's own package; no
    # comment and no placeholder is left, the secret is in, and what
    # the skeleton holds off is on.
    for line in lines:
        command, _, option = line.partition(" ")
        assert command in {"set", "delete", "add_list"}, line
        assert option.startswith(f"{package}."), line
        assert "@cloudflare." not in line, line
    assert any(secret in line for line in lines)
    assert any(line.endswith(".enabled='1'") for line in lines)
    assert not any(line.endswith(".enabled='0'") for line in lines)


def test_the_skeleton_s_time_zone_is_the_one_the_tests_expect() -> None:
    # The push tests and the upgrade drill check the zone and the
    # clock's offset after an upgrade, by config.TIME_ZONE.
    zone, _ = config.TIME_ZONE
    lines = config.batch(config.skeleton("system"), {}).splitlines()
    assert f"set system.@system[0].zonename='{zone}'" in lines
