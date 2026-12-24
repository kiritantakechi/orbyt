"""The private configuration, pushed to a router (ops/config-push).

The private repository is config-init's, filled in as an administrator
fills it: the ISP account, WireGuard's key, the tailnet login (a preauth
key of the emulated internet's headscale), a share user and the
Cloudflare tokens in the encrypted secrets, the proxy's test model
encrypted beside them. It is pushed over SSH with the harness's key, to
a router online and trusting the emulated internet.
"""

import hashlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from orbyt_tests.model.poll import until
from orbyt_tests.sandbox import cloudflare
from orbyt_tests.sandbox.isp import LOGIN
from orbyt_tests.services import certs, ddns, tunnel
from orbyt_tests.services.config import ConfigRepository
from orbyt_tests.services.proxy import (
    BACKEND,
    PROXY_MODEL,
    PROXY_MODEL_DIR,
    PROXY_MODEL_FILE,
)
from orbyt_tests.services.vpn import HEADSCALE_URL, key_pair, preauth_key

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Mapping
    from pathlib import Path

    from orbyt_tests.device.router import Router
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.services.online import Online

SHARE_USER = frozendict({"name": "pushed", "password": "pushed-secret-1"})
# The file of the proxy's model the tests push: it replaces the
# skeleton's template, of the same name.
PROXY_FILE = "proxy"
# The router's copy of a push, in a directory where root alone makes
# entries.
UPLOAD = "/var/run/orbyt-push"
# config-push's line for a service it pushed.
PUSHED_LINE = re.compile(r"^==> (\S+): pushed$", re.MULTILINE)
# The services procd knows by another name than the push does, and those
# whose process ends by itself: the ACME client once it is done, and the
# connector, which gets no answer from the stand-in for its edge.
PROCD_NAMES = frozendict({"proxy": BACKEND.name, "smb": "ksmbd"})
ENDING = (certs.SERVICE, tunnel.SERVICE)


@dataclass(frozen=True, slots=True)
class Pushed:
    """The module's repository and its secrets, for its router."""

    online: Online
    repository: ConfigRepository
    identity: Path
    wireguard_key: str
    # What the first push, of every service, said on standard error.
    first: str = ""

    @classmethod
    def create(cls, online: Online, identity: Path, workdir: Path) -> Self:
        """Fill in and commit a repository in ``workdir``.

        ``identity`` is the SSH key it is pushed with, not yet done.
        """
        network = online.network
        repository = ConfigRepository.create(workdir)
        private, _ = key_pair()
        pushed = cls(online, repository, identity, private)
        repository.write_secrets(pushed.secrets(preauth_key(network)))
        # The skeleton's dynamic DNS services and certificate, named and
        # on, for the stand-in's account, and its tunnel, on.
        cloudflare.write(network.layout.cloudflare, ddns.account())
        for config, named in (
            ("ddns", ddns.named),
            ("acme", certs.named),
            (tunnel.SERVICE, tunnel.named),
        ):
            template = repository.template(config)
            template.write_text(
                named(template.read_text(encoding="utf-8")), encoding="utf-8"
            )
        repository.write_proxy(PROXY_FILE, PROXY_MODEL)
        repository.commit("the router's configuration")
        return pushed

    @property
    def router(self) -> Router:
        """The router pushed to."""
        return self.online.router

    @property
    def services(self) -> list[str]:
        """The services the first push pushed, in its order."""
        return [str(match[1]) for match in PUSHED_LINE.finditer(self.first)]

    def secrets(
        self,
        auth_key: str,
        *,
        share_users: tuple[Mapping[str, str], ...] = (SHARE_USER,),
        token: str = ddns.TOKEN,
        tunnel_token: str = tunnel.TOKEN,
    ) -> JSONObject:
        """Return the secrets, these four among them."""
        user, password = LOGIN
        return {
            "pppoe": {"username": user, "password": password},
            "wireguard": {"private_key": self.wireguard_key},
            "tailscale": {"auth_key": auth_key, "login_server": HEADSCALE_URL},
            "smb": {"users": [dict(share_user) for share_user in share_users]},
            "cloudflare": {"api_token": token, "tunnel_token": tunnel_token},
        }

    def push(self, *, trust: bool = True) -> subprocess.CompletedProcess[str]:
        """Push the repository as it is now.

        ``trust`` pins the router's host key first.
        """
        return self.repository.push(self.router.address, self.identity, trust=trust)

    def push_uncommitted(self) -> subprocess.CompletedProcess[str]:
        """Push the repository; drop its changes since the commit."""
        try:
            return self.push()
        finally:
            self.repository.discard()

    def state(self) -> dict[str, str]:
        """Return what a push changes on the router.

        That includes the processes a reload restarts: the services'
        daemons, and the WAN's pppd, which netifd runs.
        """
        run = self.router.run
        return {
            "pushed": run(
                f"cat /etc/orbyt-config/* {PROXY_MODEL_DIR}/* {BACKEND.rendered}"
                " | sha256sum"
            ),
            "uci": run("uci export | sha256sum"),
            "pppd": run("pidof pppd || true"),
            **{
                service: str(self.router.pids(PROCD_NAMES.get(service, service)))
                for service in self.services
                if service not in ENDING
            },
        }

    def has_test_model(self) -> bool:
        """Return whether the router's proxy model is the test's."""
        digest = self.router.run(f"sha256sum {PROXY_MODEL_FILE} | cut -d' ' -f1")
        return digest == hashlib.sha256(PROXY_MODEL.encode()).hexdigest()

    def wait_issued(self) -> None:
        """Wait until the pushed certificate is issued and linked.

        A push does not wait for it.
        """
        until(
            lambda: certs.is_issued(self.router),
            timeout=certs.ISSUE_TIMEOUT,
            what="pushed certificate issued",
            notes=lambda: [self.router.log(certs.SERVICE)],
        )
