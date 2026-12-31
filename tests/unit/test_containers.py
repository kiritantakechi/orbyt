"""orbyt-containers: the data disk's Pods, with a podman of files.

podman and the data disk are the stand-in router's
(orbyt_tests.model.fake_router).
"""

import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests.model import process
from orbyt_tests.model.fake_router import BROKEN, CONTAINERS, PODS, FakeRouter
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from pathlib import Path

PROGRAM = "orbyt-containers"
IMAGES = CONTAINERS.parents[1] / "share" / PROGRAM / "images.awk"
# A declaration that says `image:` where it is no container's too: in
# comments, block scalars, lists in a container and other lists.
DECLARATION = """\
# image: no:0
kind: Pod
spec:
  containers: # the app's
    -
      # its name first
      name: a
      image: one:1   # pinned
    - command: |
        image: no:1
      image: 'two:2'
      args:
      - |
        image: no:2
      - image: no:3
    -   image: "three:3"
        env:
          - image: no:4
  volumes:
  - image: no:5
---
spec:
  initContainers:
  - image: four:4
    name: x
"""
DECLARED = ["one:1", "two:2", "three:3", "four:4"]


@pytest.fixture
def router(tmp_path: Path) -> FakeRouter:
    """Return a router whose data disk is mounted."""
    return FakeRouter.create(tmp_path)


def _declare(router: FakeRouter, name: str, image: str) -> str:
    """Declare the Pod ``name`` with ``image``; return its text."""
    text = f"kind: Pod\nspec:\n  containers:\n    - name: a\n      image: '{image}'\n"
    router.write(f"{PODS}/{name}.yaml", text)
    return text


def _apply(router: FakeRouter) -> subprocess.CompletedProcess[str]:
    """Have the Pods as they are declared."""
    return process.result(PROGRAM, "apply", env=router.environment())


def _calls(router: FakeRouter, command: str) -> list[str]:
    """Return podman's calls of ``command`` since the last asked for."""
    calls = router.read("calls").splitlines()
    router.write("calls", "")
    return [call for call in calls if call.startswith(f"podman {command}")]


def test_the_images_pulled_are_the_containers(tmp_path: Path) -> None:
    declaration = tmp_path / "pod.yaml"
    declaration.write_text(DECLARATION, encoding="utf-8")
    assert process.run("awk", "-f", IMAGES, declaration).split() == DECLARED


def test_a_changed_declaration_alone_is_played(router: FakeRouter) -> None:
    _declare(router, "a", "example.test/a:1")
    _declare(router, "b", "example.test/b:1")
    assert _apply(router).returncode == 0
    assert len(_calls(router, "kube play")) == len(router.names("pods"))
    changed = _declare(router, "b", "example.test/b:2")
    assert _apply(router).returncode == 0
    (played,) = _calls(router, "kube play")
    assert played.endswith("/b.yaml")
    assert router.read("pods/b") == changed


def test_a_pod_runs_on_while_its_new_image_cannot_be_had(router: FakeRouter) -> None:
    running = _declare(router, "a", "example.test/a:1")
    assert _apply(router).returncode == 0
    _calls(router, "")
    _declare(router, "a", f"example.test/{BROKEN}")
    applied = _apply(router)
    assert applied.returncode == 1
    assert f"{PROGRAM}: a did not come up" in applied.stderr
    assert _calls(router, "kube play") == []
    assert router.read("pods/a") == running


def test_a_pod_half_made_is_made_again(router: FakeRouter) -> None:
    running = _declare(router, "a", "example.test/a:1")
    assert _apply(router).returncode == 0
    # Its image is there, and the Pod is not made of it.
    router.write(f"{PODS}/a.yaml", f"{running}      command: [{BROKEN}]\n")
    assert _apply(router).returncode == 1
    assert router.read("pods/a") == ""
    router.write(f"{PODS}/a.yaml", running)
    assert _apply(router).returncode == 0
    assert router.read("pods/a") == running


def test_a_pod_goes_with_its_declaration(router: FakeRouter) -> None:
    _declare(router, "a", "example.test/a:1")
    _declare(router, "b", "example.test/b:1")
    assert _apply(router).returncode == 0
    (router.root / PODS / "a.yaml").unlink()
    applied = _apply(router)
    assert applied.returncode == 0
    assert f"{PROGRAM}: a is gone" in applied.stdout
    assert router.names("pods") == router.names("mnt/data/containers/applied") == ["b"]


def test_a_pod_that_did_not_come_up_is_tried_again(router: FakeRouter) -> None:
    _declare(router, "a", "example.test/a:1")
    assert _apply(router).returncode == 0
    made = _declare(router, "b", "example.test/b:1")
    router.write("offline", "")
    with subprocess.Popen([PROGRAM, "serve"], env=router.environment()) as serving:
        try:
            until(
                lambda: router.read("calls").count("podman pull") > 2,
                what="second try",
                timeout=30,
                every=0.05,
            )
        finally:
            (router.root / "offline").unlink()
        assert serving.wait(timeout=30) == 0
    assert router.read("pods/b") == made
    # The other was started once, when the disk came.
    starts = _calls(router, "pod start")
    assert starts == ["podman pod start a"]


def test_a_stop_ends_serve_between_two_commands_of_podman(router: FakeRouter) -> None:
    made = _declare(router, "a", "example.test/a:1")
    _declare(router, "b", "example.test/b:1")
    router.hold()
    with subprocess.Popen([PROGRAM, "serve"], env=router.environment()) as serving:
        router.wait_held()
        serving.terminate()
        router.release()
        serving.wait(timeout=30)
    assert router.names("pods") == ["a"]
    assert router.read("pods/a") == made
    # Nor does it end its pause first.
    router.write("offline", "")
    with subprocess.Popen([PROGRAM, "serve"], env=router.environment()) as serving:
        until(
            lambda: router.read("calls").count("podman pull") > 2,
            what="try after a pause",
            timeout=30,
            every=0.05,
        )
        serving.terminate()
        serving.wait(timeout=30)


def test_no_pod_is_played_without_the_data_disk(router: FakeRouter) -> None:
    (router.root / "mnt/data").rmdir()
    applied = _apply(router)
    assert applied.returncode == 1
    assert "the data disk is not mounted" in applied.stderr
    assert router.names("mnt") == []
