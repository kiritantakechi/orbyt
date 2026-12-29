"""release/publishing: the assembled release published.

release-publish.sh publishes what release-assemble.sh laid out
(test_assembling.py), judged by what it hands to gh, a stand-in on PATH
(orbyt_tests.model.publishing): from the commit built alone, on the
channel of its branch, every asset as it was attested.
"""

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model import process
from orbyt_tests.model.boards import load_all
from orbyt_tests.model.data import write_json
from orbyt_tests.model.keys import RELEASE
from orbyt_tests.model.outputs import MANIFEST_FILE, RELEASE_FILE, Release, Stamp
from orbyt_tests.model.publishing import BUILT, BUMP_REF, MAIN_REF, NEWER, Branch, built
from orbyt_tests.model.workflows import Workflow

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from orbyt_tests.model.boards import Board
    from orbyt_tests.model.publishing import Publisher

CAPABILITY = "release/publishing"
# The channel each branch publishes.
PUBLISHES = frozendict({MAIN_REF: "stable", BUMP_REF: "candidate"})
# The session's build signed as a bump branch's candidate.
CANDIDATE = Stamp(channel="candidate", sequence=RELEASE.sequence)
# Files of commits that run no build (build.yml's paths): documentation,
# a document renamed among them.
DOCUMENTATION = (
    frozendict({"filename": "docs/ci.md"}),
    frozendict({"filename": "openspec/changes/a-change/tasks.md"}),
    frozendict({"filename": "README.md"}),
    frozendict(
        {"filename": "docs/release-flow.md", "previous_filename": "docs/releases.md"}
    ),
)


@spec(CAPABILITY, "Publish after signing and drill", "Upgrade drill fails")
def test_nothing_is_published_without_the_drill() -> None:
    # publish runs only after every board's drill and the check
    # succeeded (no always() or failure()), and the drills after the
    # signing.
    jobs = Workflow.load("build").jobs
    assert jobs["publish"].needs == ["drill", "upgrade-drill"]
    assert jobs["publish"].condition == ""
    assert "just release-publish" in jobs["publish"].commands[-1]
    assert "sign" in jobs["drill"].needs
    # The check judges the results of the jobs it needs
    # (build/ci/test_drill_check.py).
    assert jobs["upgrade-drill"].needs == ["system-test", "sign", "drill"]


@spec(CAPABILITY, "Candidates from bump PRs, stable releases from main", "PR build")
def test_a_bump_is_a_candidate(
    signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    signed = built(signed_boards, tmp_path / "signed", release=CANDIDATE)
    result = publisher.run(signed, Branch(BUMP_REF))
    assert result.returncode == 0, result.stderr
    info = publisher.info
    assert info.prerelease
    assert info.tag.endswith(f"-{CANDIDATE.sequence}")
    args = publisher.created
    assert args is not None
    assert args[:2] == ["release", "create"]
    assert {"--prerelease", "--latest=false"} <= set(args)
    # What the release is, its manifests say, as the sign job signed
    # them (release/signing): the publish job names nothing of it.
    commands = Workflow.load("build").jobs["publish"].commands
    assert all("--prerelease" not in command for command in commands)
    assert "just release-publish" in commands[-1]


@spec(
    CAPABILITY,
    "Candidates from bump PRs, stable releases from main",
    "Post-merge build",
)
def test_main_is_a_stable_release(
    board: Board, signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    signed = built(signed_boards, tmp_path / "signed")
    result = publisher.run(signed)
    assert result.returncode == 0, result.stderr
    info = publisher.info
    assert not info.prerelease
    assert info.tag.endswith(f"-{RELEASE.sequence}")
    args = publisher.created
    assert args is not None
    assert "--latest" in args
    assert "--prerelease" not in args
    uploaded = {
        Path(arg).name for arg in args if arg.startswith(str(publisher.release))
    }
    assert f"{board.device}-repo.tar" in uploaded
    assert RELEASE_FILE not in uploaded


@spec(
    CAPABILITY,
    "A Release as its builds were signed",
    "A release signed for another branch",
)
@pytest.mark.parametrize(
    ("ref", "signed_as"),
    [
        pytest.param(MAIN_REF, CANDIDATE, id="a candidate from main"),
        pytest.param(BUMP_REF, RELEASE, id="stable from a bump branch"),
    ],
)
def test_a_release_signed_for_another_branch_is_not_published(
    signed_boards: Path,
    tmp_path: Path,
    publisher: Publisher,
    ref: str,
    signed_as: Stamp,
) -> None:
    signed = built(signed_boards, tmp_path / "signed", release=signed_as)
    result = publisher.run(signed, Branch(ref))
    assert result.returncode != 0
    branch = ref.removeprefix("refs/heads/")
    assert (
        f"{branch} publishes {PUBLISHES[ref]} releases, and its builds are signed"
        f" as {signed_as.channel}" in result.stderr
    )
    assert publisher.created is None


@spec(
    CAPABILITY,
    "A Release from a current commit alone",
    "A run its branch has moved past",
)
@pytest.mark.parametrize(
    ("status", "files"),
    [
        pytest.param(
            "ahead", [*DOCUMENTATION, {"filename": "scripts/build.sh"}], id="a script"
        ),
        pytest.param(
            "ahead",
            [{"filename": "docs/build.md", "previous_filename": "scripts/build.sh"}],
            id="a script renamed into the documentation",
        ),
        # GitHub lists 300 files at most: the rest may hold code.
        pytest.param(
            "ahead", [{"filename": f"docs/{n}.md"} for n in range(300)], id="300 files"
        ),
        pytest.param(
            "diverged", DOCUMENTATION, id="a head that does not descend from it"
        ),
    ],
)
def test_a_run_its_branch_moved_past_does_not_publish(
    signed_boards: Path,
    tmp_path: Path,
    publisher: Publisher,
    status: str,
    files: Sequence[Mapping[str, str]],
) -> None:
    signed = built(signed_boards, tmp_path / "signed")
    result = publisher.run(signed, Branch(MAIN_REF, NEWER, status, tuple(files)))
    assert result.returncode != 0
    assert f"main has moved from {BUILT} to {NEWER}" in result.stderr
    assert publisher.created is None


@spec(
    CAPABILITY,
    "A Release from a current commit alone",
    "A branch moved by documentation only",
)
def test_a_branch_moved_by_documentation_only_publishes(
    signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    signed = built(signed_boards, tmp_path / "signed")
    result = publisher.run(signed, Branch(head=NEWER, files=DOCUMENTATION))
    assert result.returncode == 0, result.stderr
    args = publisher.created
    assert args is not None
    assert args[args.index("--target") + 1] == BUILT


@spec(CAPABILITY, "A Release from a current commit alone", "Tag of a Release")
def test_a_release_is_tagged_on_the_commit_built(
    signed_boards: Path, tmp_path: Path, publisher: Publisher
) -> None:
    signed = built(signed_boards, tmp_path / "signed")
    result = publisher.run(signed)
    assert result.returncode == 0, result.stderr
    args = publisher.created
    assert args is not None
    assert args[args.index("--target") + 1] == BUILT


@pytest.fixture
def assembled(publisher: Publisher) -> Publisher:
    """Lay out a release of one board as release-assemble.sh does.

    Its manifest gives only what release-publish.sh reads of one: the
    commit BUILT and the stable channel.
    """
    board = load_all()[0]
    release = publisher.release
    release.mkdir()
    manifest = {"commit": BUILT, "release": {"channel": "stable", "sequence": 1}}
    (release / f"{board.device}-{MANIFEST_FILE}").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    (release / f"{board.device}-repo.tar").write_bytes(b"the repository")
    assets = sorted(path.name for path in release.iterdir())
    sums = process.run("sha256sum", "--", *assets, cwd=release)
    (release / "SHA256SUMS").write_text(sums, encoding="utf-8")
    info = Release(
        tag="r20261213-0000000-1",
        prerelease=False,
        notes="Built from these upstream commits\n",
        boards=(board.id,),
        assets=(*assets, "SHA256SUMS", RELEASE_FILE),
    )
    write_json(release / RELEASE_FILE, info)
    return publisher


def _release(
    number: int, tag: str, *, draft: bool, prerelease: bool = False
) -> dict[str, object]:
    """Return a release as GitHub's API lists it."""
    return {"id": number, "tag_name": tag, "draft": draft, "prerelease": prerelease}


@spec(CAPABILITY, "One Release of a run", "A publish cut short")
def test_the_draft_an_earlier_try_left_goes(assembled: Publisher) -> None:
    tag = assembled.info.tag
    result = assembled.publish(
        releases=[
            _release(1, "r20261206-0000000-0", draft=False),
            _release(2, tag, draft=True),
            # Another run's publishing may have only begun.
            _release(3, "r20261213-0000000-2", draft=True),
            # An existing tag with jq metacharacters is compared as data
            # via --arg tag rather than interpolated into a jq filter.
            _release(4, 'r20261206") | error("injected', draft=False),
        ]
    )
    assert result.returncode == 0, result.stderr
    assert assembled.left == [1, 3, 4]
    args = assembled.created
    assert args is not None
    assert args[:3] == ["release", "create", tag]
    # A malformed tag in release.json is refused before touching gh.
    write_json(
        assembled.release / RELEASE_FILE,
        assembled.info.model_copy(update={"tag": 'r20261213") | .'}),
    )
    refused = assembled.publish()
    assert refused.returncode != 0
    assert "release.json names no valid release tag" in refused.stderr


@spec(CAPABILITY, "One Release of a run", "Published already")
def test_a_release_published_already_is_left_as_it_is(assembled: Publisher) -> None:
    tag = assembled.info.tag
    result = assembled.publish(releases=[_release(1, tag, draft=False)])
    assert result.returncode == 0, result.stderr
    assert f"{tag} is published already" in result.stderr
    assert assembled.left == [1]
    assert assembled.created is None
    # A lower-sequence release on the same track is refused once a newer
    # sequence is published, while a higher-sequence candidate does not
    # block publishing an earlier stable release.
    newer = "r20261214-1111111-2"
    out_of_order = assembled.publish(releases=[_release(2, newer, draft=False)])
    assert out_of_order.returncode != 0
    assert (
        f"cannot publish {tag} (sequence 1): {newer} is published already"
        in out_of_order.stderr
    )
    assert assembled.created is None
    across_tracks = assembled.publish(
        releases=[_release(3, newer, draft=False, prerelease=True)]
    )
    assert across_tracks.returncode == 0, across_tracks.stderr
    assert assembled.created is not None


@spec(CAPABILITY, "Provenance of every Release", "Attested before it is published")
def test_every_asset_is_attested_before_it_is_published() -> None:
    publish = Workflow.load("build").jobs["publish"]
    # A token for Sigstore, and the right to store the attestations.
    assert publish.definition["permissions"] == {
        "contents": "write",
        "id-token": "write",
        "attestations": "write",
    }
    steps = publish.own_steps
    (attest,) = publish.using("actions/attest")
    assemble, publishing = publish.step("Assemble"), publish.step("Publish")
    order = [steps.index(step) for step in (assemble, attest, publishing)]
    assert order == sorted(order)
    assert publishing == steps[-1]
    # Build provenance, the action's default, of every asset SHA256SUMS
    # lists: the ones release-publish.sh publishes.
    assert attest["with"] == {
        "subject-checksums": "${{ runner.temp }}/release/SHA256SUMS"
    }
    assert '"$RUNNER_TEMP/release"' in assemble["run"]
    assert publishing["run"].endswith('just release-publish "$RUNNER_TEMP/release"')


@spec(
    CAPABILITY, "Provenance of every Release", "An asset changed after it was attested"
)
def test_an_asset_changed_after_it_was_attested_is_not_published(
    assembled: Publisher,
) -> None:
    (repo,) = assembled.release.glob("*-repo.tar")
    repo.write_bytes(b"another repository")
    result = assembled.publish()
    assert result.returncode != 0
    assert (
        f"the assets of {assembled.release} are not as they were assembled: one"
        " differs from SHA256SUMS" in result.stderr
    )
    assert assembled.created is None


@spec(
    CAPABILITY,
    "Provenance of every Release",
    "An asset the checksum file does not list",
)
def test_an_asset_the_checksums_do_not_list_is_not_published(
    assembled: Publisher,
) -> None:
    (assembled.release / "unlisted.img.gz").write_bytes(b"an image")
    info = assembled.info
    write_json(
        assembled.release / RELEASE_FILE,
        info.model_copy(update={"assets": (*info.assets, "unlisted.img.gz")}),
    )
    result = assembled.publish()
    assert result.returncode != 0
    assert (
        f"the assets of {assembled.release} are not those SHA256SUMS lists:\n"
        "  unlisted.img.gz\n" in result.stderr
    ), result.stderr
    assert assembled.created is None
