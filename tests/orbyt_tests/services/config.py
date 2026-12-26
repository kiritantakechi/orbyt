"""The private configuration and config-push (r4s-release-pipeline D6).

Here they are as the tests drive them.

``ConfigRepository.create`` runs scripts/config-init.sh with an age key
of the test's own. Its secrets, the proxy's model and uci templates
are then written the way an administrator does, sops encrypting each
file for the recipient in .sops.yaml, and ``push`` runs
scripts/config-push.sh against the router. ``batch`` is what the push
makes of one uci template, for a test that writes a service's
configuration without a push.
"""

import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, cast

from orbyt_tests.model import git, process
from orbyt_tests.model.repository import SCRIPTS_DIR

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from orbyt_tests.model.data import JSONObject

# The uci templates of the private repository's skeleton.
TEMPLATES = SCRIPTS_DIR / "config-init.d" / "uci"
# The one file of the proxy's model that the tests push.
PROXY_FILE = "proxy.toml"
# What the push takes of a template, as scripts/config-push.sh reads it:
# a line it drops (a comment, or blank), and a secret's placeholder.
DROPPED = re.compile(r"\s*(#|$)")
PLACEHOLDER = re.compile(r"@(?P<path>[a-z0-9_.]+)@")
# A push waits a minute or more after each service it pushes, however
# little the service is: every daemon procd may be restarting must have
# had the time to stop, twice honk's term_timeout of 30 s
# (quiet() of config-push.d/push/daemons.uc). The release drill's
# configuration pushes fourteen, 16 minutes in the cloud's emulator.
PUSH_TIMEOUT = 1800
# The skeleton's time zone (uci/system.uci.tmpl): its name, and the
# offset from UTC the router's clock then shows.
TIME_ZONE = ("Asia/Taipei", "+0800")


def skeleton(config: str) -> str:
    """Return the skeleton's uci template of ``config``, as it ships."""
    return (TEMPLATES / f"{config}.uci.tmpl").read_text(encoding="utf-8")


def batch(template: str, secrets: Mapping[str, str], *more: str) -> str:
    """Return the uci batch the push makes of ``template``.

    As scripts/config-push.sh does: comments and blank lines go, and
    each ``@path@`` is the secret at ``path``, here of ``secrets``,
    quoted for uci; a placeholder with no secret fails. ``more`` lines
    follow the template's, treated alike.
    """

    def secret(placeholder: re.Match[str]) -> str:
        path = placeholder["path"]
        if path not in secrets:
            msg = f"no secret {path}"
            raise LookupError(msg)
        return secrets[path].replace("'", "'\\''")

    return "\n".join(
        PLACEHOLDER.sub(secret, line)
        for line in (*template.splitlines(), *more)
        if not DROPPED.match(line)
    )


@dataclass(frozen=True, slots=True)
class ConfigRepository:
    """A private configuration repository and its secrets' age key."""

    directory: Path
    age_key: Path

    @classmethod
    def create(cls, workdir: Path) -> Self:
        """Run config-init in ``workdir``/config, with a new age key."""
        repository = cls(workdir / "config", workdir / "age.txt")
        process.run(
            SCRIPTS_DIR / "config-init.sh",
            repository.directory,
            env=repository.environment(),
        )
        return repository

    def environment(self) -> dict[str, str]:
        """Return the environment config-init and config-push run in."""
        return {
            **os.environ,
            "SOPS_AGE_KEY_FILE": str(self.age_key),
            "ORBYT_CONFIG_DIR": str(self.directory),
        }

    def _encrypt(self, name: str, plain: bytes) -> None:
        """Write the file ``name`` encrypted, as sops does.

        ``name`` is relative to the repository.
        """
        encrypted = subprocess.run(
            ["sops", "encrypt", "--filename-override", name, "/dev/stdin"],
            input=plain,
            check=True,
            capture_output=True,
            cwd=self.directory,
            env=self.environment(),
        ).stdout
        (self.directory / name).write_bytes(encrypted)

    def write_secrets(self, secrets: JSONObject) -> None:
        """Replace the secrets.

        YAML is JSON's superset: JSON goes in as it is.
        """
        self._encrypt("secrets/secrets.enc.yaml", json.dumps(secrets).encode())

    def clear(self) -> None:
        """Take out what the skeleton has the router do.

        What a test then writes is all that a push finds.
        """
        for part in ("proxy", "uci"):
            for path in (self.directory / part).iterdir():
                path.unlink()
        self.write_secrets({})

    def read_secrets(self) -> JSONObject:
        """Return the secrets as committed, decrypted."""
        return cast(
            "JSONObject",
            json.loads(
                process.run(
                    *("sops", "decrypt", "--output-type", "json"),
                    self.directory / "secrets" / "secrets.enc.yaml",
                    env=self.environment(),
                )
            ),
        )

    def write_proxy(self, model: str) -> None:
        """Replace the proxy's model, all its files, with one."""
        for path in (self.directory / "proxy").iterdir():
            path.unlink()
        self._encrypt(f"proxy/{PROXY_FILE}.enc", model.encode())

    def write_pod(self, name: str, declaration: str) -> None:
        """Replace the Pod ``name``'s declaration."""
        self._encrypt(f"pods/{name}.yaml.enc", declaration.encode())

    def template(self, config: str) -> Path:
        """Return the uci template of ``config``, a plain file."""
        return self.directory / "uci" / f"{config}.uci.tmpl"

    def commit(self, message: str) -> None:
        """Commit everything, as an administrator does after editing."""
        git.commit(self.directory, message)

    def discard(self) -> None:
        """Drop every change since the last commit.

        Files the .gitignore keeps out go too: it names only what
        config-push reads, and config-push refuses some of the rest.
        """
        git.run(self.directory, "reset", "-q", "--hard")
        git.run(self.directory, "clean", "-q", "-d", "-x", "--force")

    def trust(self, host: str) -> None:
        """Pin ``host``'s SSH host key, with config-trust.

        A router the tests boot anew has a new key: they pin it before
        every push, as an administrator does once.
        """
        process.run(SCRIPTS_DIR / "config-trust.sh", host, env=self.environment())

    def push(
        self, host: str, identity: Path, *, trust: bool = True
    ) -> subprocess.CompletedProcess[str]:
        """Run config-push against ``host`` with ``identity``.

        ``trust`` pins ``host``'s key first.
        """
        if trust:
            self.trust(host)
        try:
            return subprocess.run(
                [SCRIPTS_DIR / "config-push.sh", host, "--identity", identity],
                capture_output=True,
                encoding="utf-8",
                check=False,
                env=self.environment(),
                timeout=PUSH_TIMEOUT,
            )
        except subprocess.TimeoutExpired as expired:
            # What the push said before it was stopped, all of it: the
            # report shows only the start of the exception's own.
            said = expired.stderr or ""
            if isinstance(said, bytes):
                said = said.decode(errors="replace")
            expired.add_note(said)
            raise
