"""Unit tests of orbyt_tests.sandbox.releases and releases_api.

They are the emulated internet's Releases API stand-in and its store.
"""

import json
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model.data import write_json
from orbyt_tests.model.github import REPOSITORY
from orbyt_tests.model.outputs import RELEASE_FILE, Release
from orbyt_tests.sandbox import releases
from orbyt_tests.sandbox.internet import RELEASES

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.sandbox.net import Network

API = f"https://{RELEASES[0]}/repos/{REPOSITORY}"
# A client that connects and sends nothing yet, as a proxy's connection
# pool connects ahead of the request it will carry.
SILENT = """
import socket, sys, time
with socket.create_connection((sys.argv[1], 443)):
    print("connected", flush=True)
    time.sleep(60)
"""


def _release(directory: Path, tag: str, *, prerelease: bool) -> Path:
    """Write a release of one asset.

    The layout is release-assemble.sh's.
    """
    directory.mkdir(parents=True)
    (directory / "asset.bin").write_bytes(tag.encode() * 4096)
    info = Release(
        tag=tag, prerelease=prerelease, notes=tag, boards=(), assets=("asset.bin",)
    )
    write_json(directory / RELEASE_FILE, info)
    return directory


def _curl(
    network: Network, url: str, *options: str
) -> subprocess.CompletedProcess[bytes]:
    ca = network.layout.pki.ca
    return subprocess.run(
        network["inet"].argv("curl", "--silent", "--cacert", str(ca), *options, url),
        capture_output=True,
        check=False,
    )


@pytest.fixture(scope="module")
def published(network: Network, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Publish a stable release, then a newer candidate."""
    work = tmp_path_factory.mktemp("releases")
    root = network.layout.releases
    releases.publish(
        root, REPOSITORY, _release(work / "stable", "r1", prerelease=False)
    )
    releases.publish(
        root, REPOSITORY, _release(work / "candidate", "r2", prerelease=True)
    )
    # Another repository's releases are its own.
    releases.publish(
        root, "owner/other", _release(work / "other", "r3", prerelease=False)
    )
    return root


def test_latest_is_the_newest_stable_release(network: Network, published: Path) -> None:
    del published
    latest = json.loads(_curl(network, f"{API}/releases/latest").stdout)
    assert latest["tag_name"] == "r1"
    listed = json.loads(_curl(network, f"{API}/releases").stdout)
    assert [release["tag_name"] for release in listed] == ["r2", "r1"]
    assert listed[0]["prerelease"]


def test_requests_without_a_user_agent_are_forbidden(
    network: Network, published: Path
) -> None:
    del published
    for url in (
        f"{API}/releases/latest",
        f"https://{RELEASES[0]}/{REPOSITORY}/releases/download/r1/asset.bin",
        f"https://{RELEASES[0]}/objects/{REPOSITORY}/r1/asset.bin",
    ):
        forbidden = _curl(
            network, url, "-H", "User-Agent:", "-o", "/dev/null", "-w", "%{http_code}"
        )
        assert forbidden.stdout == b"403", url


def test_assets_download_whole_or_cut(network: Network, published: Path) -> None:
    latest = json.loads(_curl(network, f"{API}/releases/latest").stdout)
    url = latest["assets"][0]["browser_download_url"]
    object_url = f"https://{RELEASES[0]}/objects/{REPOSITORY}/r1/asset.bin"
    assert url == f"https://{RELEASES[0]}/{REPOSITORY}/releases/download/r1/asset.bin"
    redirected = _curl(
        network, url, "-o", "/dev/null", "-w", "%{http_code} %{redirect_url}"
    )
    assert redirected.stdout == f"302 {object_url}".encode()
    plain = f"http://{RELEASES[0]}/plain/asset.bin"
    releases.redirect(published, REPOSITORY, "r1", plain)
    try:
        downgraded = _curl(
            network, url, "-o", "/dev/null", "-w", "%{http_code} %{redirect_url}"
        )
        assert downgraded.stdout == f"302 {plain}".encode()
    finally:
        releases.redirect(published, REPOSITORY, "r1", None)
    assert (
        _curl(network, url, "--location").stdout
        == (published / REPOSITORY / "r1" / "asset.bin").read_bytes()
    )
    releases.cut(published, REPOSITORY, "r1", 1000)
    try:
        cut = _curl(network, url, "--location")
        assert cut.returncode != 0
        assert len(cut.stdout) == 1000
    finally:
        releases.cut(published, REPOSITORY, "r1", None)


def test_a_silent_client_holds_up_no_one(network: Network, published: Path) -> None:
    del published
    silent = subprocess.Popen(
        network["inet"].argv(sys.executable, "-c", SILENT, RELEASES[1]),
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    try:
        assert silent.stdout is not None
        assert silent.stdout.readline() == "connected\n"
        answered = _curl(network, f"{API}/releases/latest", "--max-time", "10")
        assert answered.returncode == 0, answered.stderr
    finally:
        silent.kill()
        silent.wait()
