"""Fixtures of the release upgrade drill (r4s-release-pipeline D5).

The drill's router is online, resolves and trusts the emulated internet,
and has a data disk for its local repository. Before the drill it gets
the test configuration an administrator would push: the ISP account,
honk, WireGuard's key and a share user, with config-push from a private
repository of the test's own; the drill checks that it is still there on
the upgraded slot.
"""

import hashlib
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.sandbox.isp import LOGIN
from orbyt_tests.services.config import TIME_ZONE, ConfigRepository
from orbyt_tests.services.datapath import PROXY_CONFIG
from orbyt_tests.services.drill import Drill
from orbyt_tests.services.vpn import key_pair

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.device.storage import Disk
    from orbyt_tests.model.keys import Keys
    from orbyt_tests.services.datapath import Online

SHARE_USER = frozendict({"name": "drill", "password": "drill-secret-1"})


@pytest.fixture(scope="module")
def drill_configuration(
    trusted_ca: Online, harness_key: Path, tmp_path_factory: pytest.TempPathFactory
) -> dict[str, str]:
    """Push the drill's configuration; return what it set.

    The values are as the drill records them.
    """
    repository = ConfigRepository.create(tmp_path_factory.mktemp("drill"))
    user, password = LOGIN
    private, _ = key_pair()
    repository.write_secrets(
        {
            "pppoe": {"username": user, "password": password},
            "wireguard": {"private_key": private},
            "smb": {"users": [SHARE_USER]},
            # As the skeleton holds them, for its templates of services
            # that are off: a secret a template names must be there.
            "cloudflare": {"api_token": "", "tunnel_token": ""},
        }
    )
    repository.write_proxy("config", PROXY_CONFIG)
    repository.commit("the drill's configuration")
    pushed = repository.push(trusted_ca.router.address, harness_key)
    if pushed.returncode != 0:
        pytest.fail(f"the configuration's push failed:\n{pushed.stderr}")
    proxy_sha256 = hashlib.sha256(PROXY_CONFIG.encode()).hexdigest()
    zone, offset = TIME_ZONE
    return {
        "uci get network.wan.username": user,
        "uci get network.wan.password": password,
        "uci get network.wg0.private_key": private,
        # The skeleton's time zone, and the clock in it.
        "uci get system.@system[0].zonename": zone,
        "date +%z": offset,
        # SSH by key alone, as the skeleton has it.
        "uci get dropbear.@dropbear[0].PasswordAuth": "off",
        "sha256sum </etc/honk/config.dae": f"{proxy_sha256}  -",
        # honk is on by its init script's links, which keep.d carries.
        "/etc/init.d/honk enabled && echo enabled": "enabled",
    }


@pytest.fixture(scope="module")
def drill(
    trusted_ca: Online,
    drill_configuration: dict[str, str],
    data_disk: Disk,
    signed_boards: Path,
    release_keys: Keys | None,
) -> Drill:
    """Return the drill of the signed build on the configured router."""
    del data_disk  # the local repository's place
    drill = Drill(trusted_ca, signed_boards, release_keys)
    drill.remember(drill_configuration)
    return drill
