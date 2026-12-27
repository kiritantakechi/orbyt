"""Filesystem layout of the sandbox working directory.

Each network namespace gets a dedicated subdirectory for daemon state,
alongside the sandbox CA, bind-mounted ``/etc`` files, and account home
directory.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from orbyt_tests.sandbox.pki import PKI

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class Layout:
    """Directory layout of a running sandbox."""

    root: Path

    @property
    def pki(self) -> PKI:
        """Return the test CA and server certificate directory."""
        return PKI(self.root / "pki")

    @property
    def etc(self) -> Path:
        """Return the sandbox ``/etc`` overlay directory."""
        return self.root / "etc"

    @property
    def home(self) -> Path:
        """Return the home directory shared by sandbox accounts."""
        return self.root / "home"

    def namespace(self, name: str) -> Path:
        """Return the working directory for namespace ``name``."""
        return self.root / name

    @property
    def inet(self) -> Path:
        """Return the ``inet`` namespace working directory."""
        return self.namespace("inet")

    @property
    def releases(self) -> Path:
        """Return the store directory for the Releases stand-in."""
        return self.inet / "releases"

    @property
    def cloudflare(self) -> Path:
        """Return the state directory for the Cloudflare stand-in."""
        return self.inet / "cloudflare"

    @property
    def cloudflare_edge(self) -> Path:
        """Return the contact log directory for the Cloudflare edge."""
        return self.inet / "cloudflare-edge"
