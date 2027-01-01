"""A stand-in for the router that config-push pushes to, in a directory.

Both halves of config-push run as they are, in a copy whose paths lead
below the stand-in's root and whose waits are short, and so does
orbyt-containers. uci is OpenWrt's own, the program and ucode's module;
the rest is what tests/fixtures/router holds: files as the image has
them, and commands in the place of its own, among them the ssh that
reaches the router at the address its network has, and a reload_config
that writes ubus's answers as netifd and procd would give them.
``BROKEN``, in the place of any setting, key, model or image, is what
the router would not run with.
"""

import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from orbyt_tests.model import process
from orbyt_tests.model.poll import until
from orbyt_tests.model.repository import REPO_DIR, TESTS_DIR

if TYPE_CHECKING:
    from collections.abc import Mapping

# As the files of the stand-in say them.
ADDRESS = "10.0.0.1"
WORKSTATION = "10.0.0.2"
BROKEN = "broken"
FILES = TESTS_DIR / "fixtures" / "router"
# Where the push keeps its copy, its record of what it pushed, and the
# Pods' declarations.
UPLOAD = "var/run/orbyt-push"
PUSHED = "etc/orbyt-config"
PODS = "mnt/data/containers/pods"
# The services whose init script is etc/rc.common.
SERVICES = ("honk", "ksmbd", "sing-box", "tailscale")
# What ubus answers before the first reload_config, and always.
ANSWERS = frozendict(
    {
        "network.interface.wan.status": json.dumps({"autostart": False}),
        "service.trigger_commands": json.dumps({"commands": []}),
    }
)
# ucode's module ubus, which answers with the files of ubus/.
UBUS = """\
import { readfile } from 'fs';
let answers = getenv('ROUTER') + '/ubus';
export function connect() {
    return {
        call: (object, method) => json(readfile(`${answers}/${object}.${method}`)),
        disconnect: () => true
    };
}
"""
DIRECTORIES = (
    *("etc/init.d", "etc/rc.d", "etc/tailscale", "mnt/data", "pods", "tmp"),
    *("ubus", "var/lock", "var/run"),
)
# A path of the router's in a script: below a directory of its root.
ROUTER_PATH = re.compile(r"(?<![\w.})])/(?=(?:etc|lib|mnt|proc|sys|tmp|usr|var)/)")
# The containers' program, in the repository and on the router.
CONTAINERS = REPO_DIR / "feed/utils/orbyt-containers/files/usr/sbin/orbyt-containers"
CONTAINERS_PROGRAM = "usr/sbin/orbyt-containers"
# What the scripts' copies say in place of their own, besides the paths:
# where the configuration is, which ucode's uci has compiled in, and the
# waits. A second of the push's takes 12.5 milliseconds, but for the
# time the workstation has to read what it said, five seconds in all.
REPLACED = frozendict(
    {
        "cursor()": "cursor(getenv('ROUTER') + '/etc/config')",
        "sleep(STEP * 1000)": "sleep(STEP * 25)",
        "\t\tsleep 2\n": "\t\tsleep 0.05\n",
        "READ_WAIT = 60;": "READ_WAIT = 400;",
        "timeout 5 ": "timeout 1 ",
        "LOST_WAIT=1200": "LOST_WAIT=15",
        'sleep "${pause}"': "sleep 0.1",
    }
)


def program(name: str) -> Path:
    """Return the host's program ``name``, its links followed."""
    found = shutil.which(name)
    if found is None:
        msg = f"no {name}: run in the quality shell"
        raise LookupError(msg)
    return Path(found).resolve()


@dataclass(frozen=True, slots=True)
class RouterFiles:
    """The files of a router, below ``root``."""

    root: Path

    def write(self, name: str, text: str) -> None:
        """Write the router's file ``name``, relative to its root."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, name: str) -> str:
        """Return what the router's file ``name`` holds."""
        return (self.root / name).read_text(encoding="utf-8")

    def names(self, directory: str) -> list[str]:
        """Return the names in ``directory``, none if it is missing."""
        path = self.root / directory
        return sorted(entry.name for entry in path.iterdir()) if path.is_dir() else []


@dataclass(frozen=True, slots=True)
class FakeRouter(RouterFiles):
    """A router, and in ``scripts`` what pushes to it."""

    scripts: Path

    @classmethod
    def create(cls, directory: Path) -> Self:
        """Make in ``directory`` a router no push has reached yet."""
        router = cls(directory / "router", directory / "scripts")
        shutil.copytree(FILES, router.root)
        for name in DIRECTORIES:
            (router.root / name).mkdir(parents=True)
        for service in SERVICES:
            init_script = router.root / "etc" / "init.d" / service
            init_script.symlink_to(router.root / "etc" / "rc.common")
        for method, answer in ANSWERS.items():
            router.write(f"ubus/{method}", answer)
        router.write("ubus.uc", UBUS)
        router._copy_scripts()
        router.run("reload_config")
        return router

    def _copy_scripts(self) -> None:
        """Copy the scripts, for this router and its short seconds."""
        source = REPO_DIR / "scripts"
        shutil.copytree(source / "lib", self.scripts / "lib")
        shutil.copytree(source / "config-push.d", self.scripts / "config-push.d")
        script = self.scripts / "config-push.sh"
        shutil.copy(source / script.name, script)
        program = self.root / CONTAINERS_PROGRAM
        shutil.copytree(CONTAINERS.parents[1], program.parents[1], dirs_exist_ok=True)
        left = set(REPLACED)
        for path in (script, program, *(self.scripts / "config-push.d").rglob("*.*")):
            text = ROUTER_PATH.sub(f"{self.root}/", path.read_text(encoding="utf-8"))
            left -= {ours for ours in REPLACED if ours in text}
            for ours, replacement in REPLACED.items():
                text = text.replace(ours, replacement)
            path.write_text(text, encoding="utf-8")
        if left:
            msg = f"the scripts do not say {sorted(left)}"
            raise LookupError(msg)

    def environment(self, base: Mapping[str, str] = os.environ) -> dict[str, str]:
        """Return ``base`` with the router's commands ahead of its."""
        path = [self.root / "bin", self.root / "usr/sbin", base["PATH"]]
        return {
            **base,
            "PATH": os.pathsep.join(map(str, path)),
            "ROUTER": str(self.root),
            "HOST_UCI": str(program("uci")),
            "HOST_UCODE": str(program("ucode")),
        }

    def run(self, command: str) -> str:
        """Run a shell command on the router; return its output."""
        return process.run(
            "sh", "-c", command, env=self.environment(), cwd=self.root
        ).strip()

    def hold(self) -> None:
        """Have the next check of a model, reload or Pod wait."""
        self.write("hold", "")

    def wait_held(self) -> None:
        """Wait until what ``hold`` was for has come."""
        until((self.root / "held").exists, what="held command", timeout=30, every=0.02)

    def release(self) -> None:
        """Let what ``hold`` holds go on."""
        (self.root / "hold").unlink()
        (self.root / "held").unlink(missing_ok=True)
