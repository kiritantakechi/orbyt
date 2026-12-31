"""release/device-sync: which releases the router takes, and keeps.

The stable ones alone unless it asks for candidates, whatever the
service calls them; none older than the current one; the latest three.
"""

from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.model.data import read_json, write_json
from orbyt_tests.model.keys import RELEASE
from orbyt_tests.model.outputs import Manifest, Stamp
from orbyt_tests.services.sync import LOCAL

if TYPE_CHECKING:
    from pathlib import Path

    from orbyt_tests.model.keys import Keys
    from orbyt_tests.services.sync import Releases

CAPABILITY = "release/device-sync"
KEEP = 3
# A date the router's clock is far from.
AHEAD = "2090-01-01"


@spec(CAPABILITY, "Candidates require opt-in", "Default channel")
def test_only_stable_releases_by_default(repository: Releases) -> None:
    stable = repository.publish()
    candidate = repository.publish(prerelease=True)
    ok, said = repository.sync()
    assert ok, said
    assert repository.current() == stable
    assert candidate not in repository.kept()
    # Candidates come once the administrator asks for them.
    with repository.candidates():
        ok, said = repository.sync()
    assert ok, said
    assert repository.current() == candidate


@spec(
    CAPABILITY, "Candidates require opt-in", "Candidate published as a stable release"
)
def test_a_candidate_is_never_a_stable_release(
    repository: Releases, signer: Keys, tmp_path: Path
) -> None:
    # A candidate that the release service calls the latest stable
    # release: as a token that may edit releases can.
    candidate = Stamp(channel="candidate", sequence=RELEASE.sequence)
    tag, said = repository.refuse(
        repository.signed_as(candidate, signer, tmp_path / "release")
    )
    assert "candidate release, which the stable channel does not take" in said, said
    refused = f"{tag} is not taken on the stable channel; the current release stays"
    assert refused in said
    # A router that asks for candidates takes it.
    with repository.candidates():
        ok, said = repository.sync()
    assert ok, said
    assert repository.current() == tag


@spec(CAPABILITY, "No release older than the current one", "Older release published")
def test_an_older_release_is_refused(
    repository: Releases, signer: Keys, tmp_path: Path
) -> None:
    # The current release is the build's own, or a candidate of its
    # sequence.
    older = Stamp(channel="stable", sequence=RELEASE.sequence - 1)
    tag, said = repository.refuse(
        repository.signed_as(older, signer, tmp_path / "release")
    )
    assert (
        f"of release {older.sequence}, older than the current release"
        f" {RELEASE.sequence}" in said
    ), said
    # Its manifest says so, before anything else is downloaded.
    assert all("-manifest.json" in name for name in repository.downloads(tag))


@spec(
    CAPABILITY,
    "No release older than the current one",
    "Manifest that names no release",
)
def test_a_release_of_no_sequence_is_refused(
    repository: Releases, signer: Keys, tmp_path: Path
) -> None:
    _, said = repository.refuse(
        repository.signed_as(None, signer, tmp_path / "release")
    )
    assert "names no release: a channel and a sequence" in said, said


@spec(
    CAPABILITY,
    "No release older than the current one",
    "Older release kept on the disk",
)
def test_an_older_kept_release_is_refused(
    repository: Releases, signer: Keys, tmp_path: Path
) -> None:
    router = repository.router
    previous = repository.synced()
    # A release on the disk that is older than the current one, as an
    # earlier sync kept it: the service offers it as the newest again.
    tag = repository.publish()
    older = f"{LOCAL}/releases/{tag}"
    (manifest,) = repository.assembled.glob("*-manifest.json")
    release = Stamp(channel="stable", sequence=RELEASE.sequence - 1)
    content = read_json(manifest, Manifest).model_copy(update={"release": release})
    manifest_path = tmp_path / "manifest.json"
    write_json(manifest_path, content)
    signature_path = signer.sign_file(manifest_path)
    router.run(f"cp -a {LOCAL}/releases/{previous} {older}")
    try:
        router.put(manifest_path, f"{older}/manifest.json")
        router.put(signature_path, f"{older}/manifest.json.sig")
        ok, said = repository.sync()
    finally:
        router.run(f"rm -rf {older}")
    assert not ok
    assert "older than the current release" in said, said
    assert repository.current() == previous
    assert repository.downloads(tag) == []


@spec(CAPABILITY, "Keep the most recent releases", "Sync a fourth release")
def test_the_three_latest_releases_stay(repository: Releases) -> None:
    while len(repository.kept()) < KEEP:
        repository.take()
    kept = repository.kept()
    assert len(kept) == KEEP
    tag = repository.take()
    assert repository.kept() == [tag, *kept[:-1]]


@spec(
    CAPABILITY,
    "Keep the most recent releases",
    "Releases kept from a clock that ran ahead",
)
def test_the_current_release_stays_beside_later_dates(repository: Releases) -> None:
    router = repository.router
    current = repository.synced()
    later = " ".join(f"{LOCAL}/releases/later-{number}" for number in range(KEEP))
    router.run(f"mkdir {later} && touch -d {AHEAD} {later}")
    try:
        ok, said = repository.sync()
        assert ok, said
        kept = repository.kept()
    finally:
        router.run(f"rm -rf {later}")
    assert len(kept) == KEEP
    assert current in kept
    assert repository.current() == current
