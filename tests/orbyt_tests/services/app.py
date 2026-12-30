"""Test application container Pod managed by ``orbyt-containers``.

Declares a Kubernetes Pod manifest and static IP options file on the
mounted data disk running ``uhttpd`` from the firmware-derived test OCI
image, standing in for workloads such as qBittorrent.
"""

import json
import shlex
from typing import TYPE_CHECKING, cast

from orbyt_tests.device.storage import MOUNT
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.netprobe import HTTP_PORT, PORT

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.sandbox.netprobe import Seen

POD = "web"
CONTAINER = f"{POD}-httpd"
# podman's network, which the image declares
# (/usr/share/orbyt-containers/networks/podman.json), and the Pod's
# fixed address on it.
NETWORK = "10.0.10.0/24"
ADDRESS = "10.0.10.10"
# The router's address on podman's network, where the network's resolver
# (aardvark-dns) answers.
GATEWAY = "10.0.10.1"
PODS = f"{MOUNT}/containers/pods"
WWW = f"{MOUNT}/containers/www"
START_TIMEOUT = 180
# How long the container keeps its side of a connection open for an
# answer, in seconds: a web server may drop a client that closes it.
ANSWER_TIMEOUT = 3
# The service that starts the Pods, as procd's trigger commands name it.
SERVICE = "/etc/init.d/orbyt-containers"


def declaration(image: str, name: str = POD) -> str:
    """Return the Pod's declaration, as podman kube play reads it.

    ``name`` names another Pod than the default.
    """
    return f"""\
apiVersion: v1
kind: Pod
metadata:
  name: {name}
spec:
  containers:
    - name: httpd
      image: {image}
      command: [uhttpd, -f, -p, "0.0.0.0:80", -h, /www]
      volumeMounts:
        - name: www
          mountPath: /www
  volumes:
    - name: www
      hostPath:
        path: {WWW}
        type: DirectoryOrCreate
"""


def declare(router: Router, image: str) -> None:
    """Write the Pod's declaration and its page to the data disk.

    The Pod is started afterwards.
    """
    router.run(
        f"mkdir -p {PODS} {WWW} && echo {POD} >{WWW}/index.html"
        f" && printf %s {shlex.quote(declaration(image))} >{PODS}/{POD}.yaml"
        f" && echo --ip={ADDRESS} >{PODS}/{POD}.options"
        f" && {SERVICE} restart"
    )


def probe(router: Router, host: str, port: int = PORT) -> Seen:
    """Ask a probe server about a connection from the app container.

    The container's busybox has nc.
    """
    output = router.run(f"podman exec {CONTAINER} nc {host} {port} </dev/null")
    return cast("Seen", json.loads(output))


def asked(router: Router, host: str, name: str) -> str:
    """Return the status line of ``host``'s web server for ``name``.

    The app container asks; the result is "" without an answer.
    """
    return router.run(
        f"{{ printf 'GET / HTTP/1.0\\r\\nHost: {name}\\r\\n\\r\\n'"
        f"; sleep {ANSWER_TIMEOUT}; }}"
        f" | podman exec -i {CONTAINER} nc {host} {HTTP_PORT} | head -n 1"
    ).rstrip()


def running(router: Router) -> str | None:
    """Return the app container's ID while it runs."""
    state = router.run(
        f"podman container inspect --format '{{{{.State.Running}}}} {{{{.Id}}}}'"
        f" {CONTAINER}"
        " 2>/dev/null || true"
    ).split()
    return state[1] if state[:1] == ["true"] else None


def started(router: Router) -> str:
    """Return when the app container last started, as podman records it.

    The result is "" while the container is gone.
    """
    return router.run(
        f"podman container inspect --format '{{{{.State.StartedAt}}}}' {CONTAINER}"
        " 2>/dev/null || true"
    )


def wait_running(router: Router) -> str:
    """Wait until the app container runs; return its ID.

    Fail with orbyt-containers' log if it does not.
    """
    return until(
        lambda: running(router),
        timeout=START_TIMEOUT,
        what=f"{CONTAINER} running",
        notes=lambda: [router.log("orbyt-containers")],
    )
