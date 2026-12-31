"""config-push, from the workstation to the router's services.

Both halves run, against a stand-in of the router
(orbyt_tests.model.fake_router).
"""

import os
import shutil
import signal
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model import process
from orbyt_tests.model.fake_router import (
    ADDRESS,
    BROKEN,
    PODS,
    PUSHED,
    UPLOAD,
    WORKSTATION,
    FakeRouter,
)
from orbyt_tests.model.poll import until
from orbyt_tests.services.config import ConfigRepository

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

OTHER_ADDRESS = "10.0.7.1"
AUTH_KEY = "orbyt-test-auth-key"
PASSWORD = "two  blanks "
POD = "kind: Pod\nspec:\n  containers:\n    - image: example.test/web:1\n"
BROKEN_POD = POD.replace("web:1", BROKEN)
# A push's end, however it comes, in the stand-in's short seconds.
PUSH_TIMEOUT = 60
# What a push keeps of the service it is at, and what undoes it at boot.
UNDO = "etc/orbyt-push"
HOOK = "etc/rc.d/S01orbyt-push"


@dataclass(frozen=True, slots=True)
class Workstation:
    """What pushes ``repository`` to ``router``."""

    repository: ConfigRepository
    router: FakeRouter

    def start(self, *options: str) -> subprocess.Popen[str]:
        """Start a push, with config-push's ``options``."""
        return subprocess.Popen(
            [self.router.scripts / "config-push.sh", ADDRESS, *options],
            stderr=subprocess.PIPE,
            encoding="utf-8",
            env=self.router.environment(self.repository.environment()),
        )

    def push(self, *options: str) -> tuple[int, str]:
        """Push; return the exit status and what the push said."""
        with self.start(*options) as pushing:
            _, said = pushing.communicate(timeout=PUSH_TIMEOUT)
            return pushing.wait(), said

    def configure(self, config: str, *lines: str) -> None:
        """Make ``lines`` the uci template of ``config``."""
        text = "".join(f"{line}\n" for line in lines)
        self.repository.template(config).write_text(text, encoding="utf-8")

    def share(self, *users: str) -> None:
        """Make ``users`` the share users."""
        self.repository.write_secrets(
            {"smb": {"users": [{"name": user, "password": PASSWORD} for user in users]}}
        )


@pytest.fixture(scope="module")
def skeleton(tmp_path_factory: pytest.TempPathFactory) -> ConfigRepository:
    """Return a repository that has the router do nothing yet."""
    repository = ConfigRepository.create(tmp_path_factory.mktemp("skeleton"))
    repository.clear()
    (repository.directory / "known_hosts").write_text(
        "router ssh-ed25519 AAAA\n", encoding="utf-8"
    )
    return repository


@pytest.fixture
def workstation(skeleton: ConfigRepository, tmp_path: Path) -> Workstation:
    """Return a workstation with an empty repository, and its router."""
    directory = tmp_path / "config"
    shutil.copytree(skeleton.directory, directory)
    return Workstation(
        ConfigRepository(directory, skeleton.age_key), FakeRouter.create(tmp_path)
    )


def _uci(router: FakeRouter, option: str) -> str:
    """Return the router's ``option``, nothing for one it has not."""
    return router.run(f"uci -q get {option} || true")


def _is_over(router: FakeRouter) -> bool:
    """Return whether the router keeps nothing to undo."""
    return not (router.root / UNDO).exists() and not (router.root / HOOK).exists()


@contextmanager
def _power_cut(workstation: Workstation) -> Generator[None]:
    """Cut the power while the router changes the first service.

    The router boots after the block.
    """
    router = workstation.router
    router.hold()
    with workstation.start() as pushing:
        router.wait_held()
        pid = int(router.read(f"{UPLOAD}/process"))
        router.write("address", "")
        # Rename /var/run before killing the push so runtime files
        # vanish before the lock releases; open fds write to lost.
        lost = (router.root / "var/run").rename(router.root / "lost")
        os.killpg(pid, signal.SIGKILL)
        router.release()
        shutil.rmtree(lost)
        yield
        router.run(HOOK)
        (router.root / "var/run").mkdir()
        router.run("reload_config")
        _, said = pushing.communicate(timeout=PUSH_TIMEOUT)
    assert pushing.returncode == 1, said
    assert f"the push is no longer on {ADDRESS}" in said


def test_every_service_is_pushed_once(workstation: Workstation) -> None:
    router, repository = workstation.router, workstation.repository
    workstation.configure("app", "set app.main.setting='1'")
    workstation.configure("network", "set network.guest=interface")
    repository.write_proxy("[route]\n")
    repository.write_pod("web", POD)
    repository.write_secrets(
        {
            "smb": {"users": [{"name": "share", "password": PASSWORD}]},
            "tailscale": {"auth_key": AUTH_KEY},
        }
    )
    status, said = workstation.push()
    assert status == 0, said
    pushed = [line.split()[1] for line in said.splitlines() if ": pushed" in line]
    assert pushed == [
        *("network:", "proxy:"),
        *("app:", "pods:", "smb:", "tailscale:"),
    ]
    assert said.endswith(f"==> pushed to {ADDRESS}\n")
    assert _uci(router, "network.guest") == "interface"
    assert router.read("etc/orbyt-proxy/proxy.toml") == "[route]\n"
    assert router.names(PODS) == ["web.yaml"]
    assert router.read("etc/ksmbd/ksmbdpwd.db") == f"share:{PASSWORD}\n"
    calls = router.read("calls")
    assert "--advertise-routes=10.0.0.0/24" in calls
    assert AUTH_KEY not in calls
    assert router.names("var/run") == ["orbyt-push.lock"]
    assert _is_over(router)
    status, said = workstation.push()
    assert status == 0, said
    assert said.count(": unchanged") == len(pushed)
    assert router.read("calls") == calls


def test_a_push_checks_before_it_changes(workstation: Workstation) -> None:
    router = workstation.router
    workstation.configure("app", "set app.main.token='kept secret'")
    workstation.repository.write_proxy(BROKEN)
    status, said = workstation.push()
    assert status == 1
    assert "the model does not render for sing-box" in said
    assert said.endswith(f"{ADDRESS} is unchanged\n")
    assert _uci(router, "app.main.token") == ""
    assert router.run("uci changes") == ""
    assert router.names("tmp") == []
    assert router.names("var/run") == ["orbyt-push.lock"]


@pytest.mark.parametrize(
    ("batch", "reason"),
    [
        pytest.param("set app.main", ": Invalid argument", id="a line uci refuses"),
        pytest.param("add app app", ": uci add makes a", id="a section with no name"),
    ],
)
def test_a_batch_uci_would_not_take_is_refused(
    workstation: Workstation, batch: str, reason: str
) -> None:
    workstation.configure("app", "set app.main.setting='1'", batch)
    status, said = workstation.push()
    assert status == 1
    assert "app.uci: " in said
    assert reason in said
    assert _uci(workstation.router, "app.main.setting") == ""


def test_changes_the_web_interface_holds_stop_a_push(workstation: Workstation) -> None:
    router = workstation.router
    workstation.configure("app", "set app.main.setting='1'")
    router.write("var/run/rpcd/uci-0a1b/app", "app.main.setting='2'\n")
    status, said = workstation.push()
    assert status == 1
    assert "the web interface holds uncommitted changes to app" in said
    assert _uci(router, "app.main.setting") == ""


def test_pods_need_the_data_disk(workstation: Workstation) -> None:
    router = workstation.router
    (router.root / "mnt/data").rmdir()
    workstation.repository.write_pod("web", POD)
    status, said = workstation.push()
    assert status == 1
    assert "pods: the data disk, which holds the Pods, is not mounted" in said
    assert router.names("mnt") == []


def test_a_service_that_does_not_come_back_is_put_back(
    workstation: Workstation,
) -> None:
    router = workstation.router
    before = router.read("etc/config/app")
    workstation.configure("app", f"set app.main.setting='{BROKEN}'")
    workstation.repository.write_pod("web", BROKEN_POD)
    workstation.share("share")
    status, said = workstation.push()
    assert status == 1
    assert "app: stopped: app/instance1" in said
    assert "app is back with its previous configuration" in said
    assert "pods is back with its previous configuration" in said
    assert router.read("etc/config/app") == before
    # The declaration was not there before the push.
    assert router.names(PODS) == []
    # The push went on after both, and the next takes them up again.
    assert "smb: pushed" in said
    assert router.names(PUSHED) == ["smb"]
    assert _is_over(router)


def test_a_refused_login_keeps_the_earlier_one(workstation: Workstation) -> None:
    router = workstation.router
    router.write("etc/tailscale/tailscaled.state", "logged in\n")
    workstation.repository.write_secrets({"tailscale": {"auth_key": BROKEN}})
    status, said = workstation.push()
    assert status == 1
    assert "tailscale is back with its previous configuration" in said
    assert router.read("etc/tailscale/tailscaled.state") == "logged in\n"
    assert "tailscale restart" in router.read("calls")


def test_a_service_switched_off_may_stop(workstation: Workstation) -> None:
    workstation.configure("app", "set app.main.enabled='0'")
    status, said = workstation.push()
    assert status == 0, said
    assert "app: pushed" in said


def test_what_leaves_the_repository_leaves_the_router(
    workstation: Workstation,
) -> None:
    router = workstation.router
    workstation.repository.write_pod("web", POD)
    workstation.share("first", "second")
    assert workstation.push()[0] == 0
    (workstation.repository.directory / "pods/web.yaml.enc").unlink()
    workstation.share("second")
    status, said = workstation.push()
    assert status == 0, said
    assert router.names(PODS) == []
    assert router.names("pods") == []
    assert router.read("etc/ksmbd/ksmbdpwd.db") == f"second:{PASSWORD}\n"
    for accounts in ("etc/passwd", "etc/group"):
        assert "second:" in router.read(accounts)
        assert "first:" not in router.read(accounts)
        assert "network:x:101:" in router.read(accounts)
    # Of the Pods there is nothing left to push.
    _, said = workstation.push()
    assert said.count(": unchanged") == 1


@pytest.mark.parametrize(
    ("secrets", "refusal"),
    [
        pytest.param(
            {"tailscale": {"auth_key": "two words"}},
            "tailscale.auth_key must be a single ASCII token without whitespace",
            id="auth key with whitespace",
        ),
        pytest.param(
            {
                "tailscale": {
                    "login_server": "https://headscale.test --exit-node=1.2.3.4"
                }
            },
            "tailscale.login_server must be an https URL",
            id="login server with an option",
        ),
        pytest.param(
            {"tailscale": {"login_server": "http://headscale.test"}},
            "tailscale.login_server must be an https URL",
            id="login server over http",
        ),
        pytest.param(
            {"tailscale": ["not-an-object"]},
            "tailscale.auth_key must be a single ASCII token without whitespace",
            id="non-object tailscale",
        ),
        pytest.param(
            {"smb": {"users": [{"name": "share:0:0", "password": PASSWORD}]}},
            "smb.users: a name is lowercase letters",
            id="share user with passwd fields",
        ),
        pytest.param(
            {"smb": {"users": [{"name": "share", "password": "one\nother 1"}]}},
            "a password is a line of its own",
            id="password of two lines",
        ),
        pytest.param(
            {
                "smb": {
                    "users": [
                        {"name": "share", "password": PASSWORD},
                        {"name": "share", "password": PASSWORD},
                    ]
                }
            },
            "smb.users: duplicate user name",
            id="duplicate share user",
        ),
        pytest.param(
            {"smb": "not-an-object"},
            "smb.users: a name is lowercase letters",
            id="non-object smb",
        ),
        pytest.param(
            {"cloudflare": {"api_token": "tok'; touch /tmp/injected; '"}},
            "cloudflare.api_token must be letters, digits, ., _ or -",
            id="cloudflare api token shell injection",
        ),
        pytest.param(
            {"cloudflare": ["not-an-object"]},
            "cloudflare.api_token must be letters, digits, ., _ or -",
            id="non-object cloudflare",
        ),
        pytest.param(
            {"cloudflare": {"tunnel_token": "tok with space"}},
            "cloudflare.tunnel_token must be a single ASCII token without whitespace",
            id="cloudflare tunnel token with whitespace",
        ),
        pytest.param(
            {"cloudflare": {"tunnel_token": "tok\nnext"}},
            "cloudflare.tunnel_token must be a single ASCII token without whitespace",
            id="cloudflare tunnel token multiline",
        ),
        pytest.param(
            {"wireguard": {"private_key": "key'$(id)"}},
            "wireguard.private_key must be base64 characters",
            id="wireguard private key injection",
        ),
        pytest.param(
            {"wireguard": "not-an-object"},
            "wireguard.private_key must be base64 characters",
            id="non-object wireguard",
        ),
    ],
)
def test_a_value_for_a_shell_or_an_account_is_refused(
    workstation: Workstation, secrets: dict[str, object], refusal: str
) -> None:
    workstation.repository.write_secrets(secrets)
    status, said = workstation.push()
    assert status == 1
    assert said.startswith("error: "), said
    assert refusal in said, said
    assert not (workstation.router.root / "calls").exists()
    assert workstation.router.names("var/run") == []


@pytest.mark.parametrize(
    ("name", "refusal"),
    [
        *(
            (
                reserved,
                (
                    f"uci/{reserved}.uci.tmpl: {reserved} is a non-UCI service of"
                    " config-push, not a UCI batch template"
                ),
            )
            for reserved in ("pods", "proxy", "smb", "tailscale")
        ),
        (
            "orbyt-proxy",
            (
                "uci/orbyt-proxy.uci.tmpl: a push does not switch the proxy's"
                " backend: orbyt-proxy use does, on the router"
            ),
        ),
        (
            "Bad.Name",
            (
                "uci/Bad.Name.uci.tmpl: a template's name is lowercase letters,"
                " digits, _ and -"
            ),
        ),
    ],
)
def test_a_reserved_or_invalid_uci_template_name_is_refused(
    workstation: Workstation, name: str, refusal: str
) -> None:
    workstation.configure(name, "set app.main.setting='1'")
    status, said = workstation.push()
    assert status == 1
    assert refusal in said, said
    assert workstation.router.names("var/run") == []


def test_a_system_account_is_no_share_user(workstation: Workstation) -> None:
    router = workstation.router
    before = router.read("etc/passwd")
    workstation.share("network")
    status, said = workstation.push()
    assert status == 1
    assert "smb: network is a system account, not a share user" in said
    assert f"{ADDRESS} is unchanged" in said
    assert router.read("etc/passwd") == before


def test_a_push_that_moves_the_router_goes_on_there(workstation: Workstation) -> None:
    router = workstation.router
    workstation.configure("network", f"set network.lan.ipaddr='{OTHER_ADDRESS}'")
    workstation.share("share")
    status, said = workstation.push("--new-host", OTHER_ADDRESS)
    assert status == 0, said
    assert f"{ADDRESS} does not answer" in said
    assert "network: pushed" in said
    assert "smb: pushed" in said
    assert said.endswith(f"==> pushed to {OTHER_ADDRESS}\n")
    assert router.names("var/run") == ["orbyt-push.lock"]


def test_a_push_that_cuts_the_router_off_is_put_back(
    workstation: Workstation,
) -> None:
    router = workstation.router
    workstation.configure("network", f"set network.lan.ipaddr='{OTHER_ADDRESS}'")
    workstation.share("share")
    status, said = workstation.push()
    assert status == 1
    assert "network: no new connection has reached the router" in said
    assert "network is back with its previous configuration" in said
    assert _uci(router, "network.lan.ipaddr") == ADDRESS
    # The push ended with it.
    assert "smb: pushed" not in said
    assert router.names(PUSHED) == []


def test_a_push_left_before_it_changes_anything_goes(
    workstation: Workstation,
) -> None:
    router = workstation.router
    workstation.repository.write_proxy("[route]\n")
    router.hold()
    with workstation.start() as pushing:
        router.wait_held()
        pushing.send_signal(signal.SIGINT)
        router.release()
        _, said = pushing.communicate(timeout=PUSH_TIMEOUT)
    assert pushing.returncode == 128 + signal.SIGINT, said
    assert router.names("var/run") == ["orbyt-push.lock"]
    assert router.names(PUSHED) == []


def test_a_push_left_while_it_changes_a_service_puts_it_back(
    workstation: Workstation,
) -> None:
    router = workstation.router
    workstation.configure("app", "set app.main.setting='kept secret'")
    router.hold()
    with workstation.start() as pushing:
        router.wait_held()
        assert _uci(router, "app.main.setting") == "kept secret"
        router.run("uci set network.lan.mtu=1400 && uci commit network")
        pushing.send_signal(signal.SIGINT)
        _, said = pushing.communicate(timeout=PUSH_TIMEOUT)
    assert "the push goes on on the router" in said
    # Staged seen.new alongside seen from a concurrent follow() update
    # must survive push.uc's end-of-push directory cleanup.
    router.write(f"{UPLOAD}/seen.new", "12\n")
    router.release()
    until(
        lambda: "failed" in router.run(f"cat {UPLOAD}/state"),
        what="end of the push",
        timeout=PUSH_TIMEOUT,
        every=0.1,
    )
    assert _uci(router, "app.main.setting") == ""
    # What the router was told meanwhile, of another package, stays.
    assert _uci(router, "network.lan.mtu") == "1400"
    assert "app is back with its previous" in router.read(f"{UPLOAD}/log")
    # What was sent went with the push, while seen and seen.new stay.
    assert router.run(f"grep -r 'kept secret' {UPLOAD} || true") == ""
    assert {"seen", "seen.new"} <= set(router.names(UPLOAD))
    assert workstation.push()[0] == 0


def test_a_push_the_power_cut_ended_is_undone_at_boot(
    workstation: Workstation,
) -> None:
    router = workstation.router
    before = router.read("etc/config/network")
    workstation.configure("network", f"set network.lan.ipaddr='{OTHER_ADDRESS}'")
    with _power_cut(workstation):
        assert _uci(router, "network.lan.ipaddr") == OTHER_ADDRESS
    # The router answers where it did before the push.
    assert router.read("etc/config/network") == before
    assert router.read("address") == f"{ADDRESS}\n"
    assert router.names(PUSHED) == []
    assert _is_over(router)


def test_the_next_push_undoes_what_the_boot_could_not(
    workstation: Workstation,
) -> None:
    router = workstation.router
    data, unplugged = router.root / "mnt/data", router.root / "unplugged"
    workstation.repository.write_pod("web", POD)
    with _power_cut(workstation):
        data.rename(unplugged)
    unplugged.rename(data)
    assert router.names(PODS) == ["web.yaml"]
    (workstation.repository.directory / "pods/web.yaml.enc").unlink()
    status, said = workstation.push()
    assert status == 0, said
    assert "pods is back with its previous configuration" in said
    assert router.names(PODS) == []
    assert _is_over(router)


def test_the_data_disk_s_mount_undoes_what_the_boot_could_not(
    workstation: Workstation,
) -> None:
    router = workstation.router
    data, unplugged = router.root / "mnt/data", router.root / "unplugged"
    workstation.repository.write_pod("web", POD)
    with _power_cut(workstation):
        data.rename(unplugged)
    assert not _is_over(router)
    unplugged.rename(data)
    router.run("orbyt-containers serve")
    assert router.names(PODS) == router.names("pods") == []
    assert _is_over(router)


def test_a_second_push_is_refused_while_the_first_runs(
    workstation: Workstation,
) -> None:
    router = workstation.router
    workstation.configure("app", "set app.main.setting='1'")
    router.hold()
    with workstation.start() as first:
        router.wait_held()
        status, said = workstation.push()
        router.release()
        _, first_said = first.communicate(timeout=PUSH_TIMEOUT)
    assert status == 1
    assert f"the push from {WORKSTATION} of" in said
    assert said.endswith(f"{ADDRESS} is unchanged\n")
    assert first.returncode == 0, first_said
    assert _uci(router, "app.main.setting") == "1"


def test_an_upload_cut_off_is_refused_whole(workstation: Workstation) -> None:
    router = workstation.router
    workstation.repository.write_pod("web", POD)
    assert workstation.push()[0] == 0
    receive = router.scripts / "config-push.d" / "receive.sh"
    # What the archive's name is not the sum of, with no Pod in it.
    upload = process.result(
        router.root / "bin" / "ssh",
        f"root@{ADDRESS}",
        f"set -- 0123\n{receive.read_text(encoding='utf-8')}",
        env=router.environment(),
        stdin="the start of an archive",
    )
    assert upload.returncode == 1
    assert "the upload was cut off" in upload.stderr
    assert router.names("var/run") == ["orbyt-push.lock"]
    assert router.names(PODS) == ["web.yaml"]
