"""A stand-in for gh, the GitHub CLI, with a repository as data.

It answers the gh calls of scripts/cache-room.sh,
scripts/cache-prune.sh, scripts/release-publish.sh,
scripts/runs-cancel.sh and scripts/toolchain-pull.sh (build-integrity
D5, D6; release-integrity D6; release-freshness D2; toolchain-registry
D2; failure-paths D20) as GitHub's API would for the repository a JSON
file describes: its caches and releases, which it deletes as they are
deleted, and its runs, which end as they are cancelled, so that a test
reads what is left; its branches and their heads; the heads of the pull
requests merged from each branch; how two commits compare; the files
main's build attested. A release it is asked to create it records
instead, its arguments in gh.args beside the file.
``orbyt_tests.model.github`` installs it as gh, which runs it
with the repository's file, then gh's arguments.
"""

import hashlib
import itertools
import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from orbyt_tests.model.command_line import option

if TYPE_CHECKING:
    from orbyt_tests.model.data import JSONObject

# When the stand-in's pull requests were merged: any time will do.
MERGED_AT = "2026-01-01T00:00:00Z"


def _fields(args: list[str]) -> dict[str, str]:
    """Return the fields a call passes with -f, by name."""
    return dict(
        value.split("=", 1) for flag, value in itertools.pairwise(args) if flag == "-f"
    )


def _answer(args: list[str], value: object) -> None:
    """Print ``value`` as gh prints an answer, through --jq if given."""
    jq = option(args, "--jq")
    if jq is None:
        print(json.dumps(value))  # noqa: T201 # gh's answer
    else:
        subprocess.run(
            ["jq", "-r", jq], input=json.dumps(value), encoding="utf-8", check=True
        )


def _caches(github: JSONObject, ref: str | None) -> list[JSONObject]:
    """Return the caches of ``ref``, or all, newest first."""
    found = [cache for cache in github["caches"] if ref is None or cache["ref"] == ref]
    return sorted(found, key=lambda cache: cache["id"], reverse=True)


def _actions(github: JSONObject, args: list[str], path: str) -> None:
    """Answer a call about the caches' size or the build's runs."""
    if path == "cache/usage":
        size = sum(cache["size"] for cache in github["caches"])
        _answer(args, {"active_caches_size_in_bytes": size})
        return
    runs = github["runs"]
    if path == "workflows/build.yml/runs":
        branch = _fields(args)["branch"]
        found = [run for run in runs if run["head_branch"] == branch]
        _answer(args, {"workflow_runs": found})
        return
    _, number, asked = path.split("/")
    (run,) = (run for run in runs if str(run["id"]) == number)
    if asked == "jobs":
        _answer(args, {"jobs": run["jobs"]})
    elif run["status"] == "completed":
        sys.exit("gh: Cannot cancel a workflow run that is completed. (HTTP 409)")
    else:
        run["status"] = "completed"


def _releases(github: JSONObject, args: list[str], path: str) -> None:
    """Answer a call for the releases, or to delete one."""
    if path:
        github["releases"] = [
            release for release in github["releases"] if str(release["id"]) != path
        ]
    else:
        _answer(args, github["releases"])


def _api(github: JSONObject, args: list[str]) -> None:
    """Answer a call of gh api."""
    path = next(arg for arg in args[1:] if not arg.startswith("--"))
    base = f"repos/{github['repository']}"
    if path == base:
        _answer(args, {"default_branch": "main"})
    elif path.startswith(f"{base}/actions/"):
        _actions(github, args, path.removeprefix(f"{base}/actions/"))
    elif path.startswith(f"{base}/releases"):
        _releases(github, args, path.removeprefix(f"{base}/releases").lstrip("/"))
    elif path == f"{base}/branches":
        heads = github["heads"]
        _answer(
            args,
            [
                {"name": name, "commit": {"sha": heads.get(name, github["head"])}}
                for name in github["branches"]
            ],
        )
    elif path == f"{base}/pulls" and _fields(args).get("state") == "closed":
        # A branch's closed pull requests (head=owner:branch), of which
        # the repository describes the merged ones.
        branch = _fields(args)["head"].split(":", 1)[1]
        merged = github["merged"].get(branch, [])
        _answer(
            args, [{"merged_at": MERGED_AT, "head": {"sha": sha}} for sha in merged]
        )
    elif path.startswith(f"{base}/git/ref/heads/"):
        name = path.removeprefix(f"{base}/git/ref/heads/")
        _answer(args, {"object": {"sha": github["heads"].get(name, github["head"])}})
    elif path.startswith(f"{base}/compare/main..."):
        _answer(args, {"status": github["compare"][path.split("...", 1)[1]]})
    elif path.startswith(f"{base}/compare/") and path in github["changes"]:
        _answer(args, github["changes"][path])
    elif path.startswith(f"{base}/pulls/"):
        _answer(args, {"state": github["pulls"][path.rsplit("/", 1)[1]]})
    else:
        sys.exit(f"no answer for {path}")


def _verify(github: JSONObject, args: list[str]) -> None:
    """Answer gh attestation verify of a file, as main's build signs.

    It passes for a file main's run of the build workflow attested, on
    a runner of GitHub's, when the call asks for exactly that.
    """
    repository = github["repository"]
    digest = hashlib.sha256(Path(args[2]).read_bytes()).hexdigest()
    asked = (
        option(args, "--repo") == repository
        and option(args, "--signer-workflow")
        == f"{repository}/.github/workflows/build.yml"
        and option(args, "--source-ref") == "refs/heads/main"
        and "--deny-self-hosted-runners" in args
    )
    if not asked or digest not in github["attested"]:
        sys.exit(f"no attestation of main's build for {args[2]}")


def main(described: Path, args: list[str]) -> None:
    """Answer gh ``args`` for the repository ``described`` describes.

    What the call changes goes back to the file.
    """
    github = json.loads(described.read_text(encoding="utf-8"))
    match args[:2]:
        case ["cache", "list"]:
            _answer(args, _caches(github, option(args, "--ref")))
        case ["cache", "delete"] if "--all" in args:
            gone = {cache["id"] for cache in _caches(github, option(args, "--ref"))}
            github["caches"] = [
                cache for cache in github["caches"] if cache["id"] not in gone
            ]
        case ["cache", "delete"]:
            github["caches"] = [
                cache for cache in github["caches"] if str(cache["id"]) != args[2]
            ]
        case ["api", *_]:
            _api(github, args)
        case ["attestation", "verify"]:
            _verify(github, args)
        case ["release", "create"]:
            text = "".join(f"{arg}\n" for arg in args)
            described.with_name("gh.args").write_text(text, encoding="utf-8")
        case _:
            sys.exit(f"unexpected gh {args}")
    described.write_text(json.dumps(github), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
