"""services/containers: podman on the data disk.

It sits behind fw4 and einat like the LAN, and behind the proxy, which
test_proxy.py has.

The app Pod (orbyt_tests.services.app) runs from the test image in the
emulated internet's registry: uhttpd serving a page of the data disk, at
a fixed address.
"""

import shlex
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.device.pages import LUCI_ORBYT, page_answer
from orbyt_tests.device.paths import scratch
from orbyt_tests.device.storage import MOUNT
from orbyt_tests.model.poll import until
from orbyt_tests.sandbox.netprobe import HTTP_PORT, PORT
from orbyt_tests.sandbox.topology import DIRECT_TARGET
from orbyt_tests.services import app
from orbyt_tests.services.config import ConfigRepository
from orbyt_tests.services.nat import EINAT_PORTS, EINAT_TABLE
from orbyt_tests.services.proxy import BACKEND
from orbyt_tests.services.vpn import tailscale_tables

if TYPE_CHECKING:
    from orbyt_tests.device.router import Router
    from orbyt_tests.device.storage import Disk
    from orbyt_tests.model.data import JSONObject
    from orbyt_tests.sandbox.net import Netns
    from orbyt_tests.services.online import Online
    from orbyt_tests.services.vpn import Tailnet, WireGuard

CAPABILITY = "services/containers"
STORAGE = f"{MOUNT}/containers/storage"
# A Pod that comes with a push, and goes with another.
PUSHED_POD = "pushed"
# How long the Pods' service may take to start the Pods and end.
APPLY_TIMEOUT = 300
EXPOSED_PORT = 8080
FIREWALL_TIMEOUT = 30
# How long ts-peer may take to send through its new subnet route.
ROUTE_TIMEOUT = 60
# Nothing of an app may be in the image (the app containers' spec).
NATIVE_APPS = ("qbittorrent", "libtorrent", "qt6", "qt5", "qtbase")
# podman commands started at once, how many each runs in a row, and how
# often, on a scratch storage whose run root keeps moving
# (podman-at-once.sh beside this module says how).
AT_ONCE = 8
IN_A_ROW = 3
ROUNDS = 10
AT_ONCE_DRIVER = Path(__file__).with_name("podman-at-once.sh")
SCRATCH = "/var/run/concurrency"


@pytest.fixture(scope="module")
def pod(app_pod: Online, proxy: Online) -> Online:
    """Return the router with the app Pod running, the proxy on."""
    del proxy  # running for the module
    return app_pod


@pytest.fixture(scope="module")
def storage(trusted_ca: Online, data_disk: Disk) -> Online:
    """Return the router trusting the registry, with the data disk."""
    del data_disk  # podman's storage
    return trusted_ca


def _fetch(client: Netns, url: str) -> str | None:
    """Return the body at ``url``, or None when the request fails."""
    try:
        return client.run("curl", "--silent", "--fail", "--max-time", "5", url)
    except subprocess.CalledProcessError:
        return None


def _image_field(router: Router, image: str, field: str) -> str:
    """Return a field of ``image``, as podman image inspect names it."""
    return router.run(f"podman image inspect --format '{{{{{field}}}}}' {image}")


@spec(CAPABILITY, "Containers stored on the data disk", "Pull an image")
def test_pull_goes_to_the_data_disk(storage: Online, fresh_image: str) -> None:
    router = storage.router
    mark = scratch(f"pull-{time.time_ns()}")
    # An image of its own, so that the pull writes all of it, whatever
    # the module pulled before.
    router.run(f"touch {mark} && podman pull --quiet {fresh_image}", timeout=300)
    try:
        assert router.run("podman info --format '{{.Store.GraphRoot}}'") == STORAGE
        layer = _image_field(router, fresh_image, ".GraphDriver.Data.UpperDir")
        assert layer.startswith(f"{STORAGE}/")
        # The boot disk's overlay took no part of it: what little came
        # there since came from elsewhere (ksmbd starting on the same
        # mount writes a few bytes).
        size = int(_image_field(router, fresh_image, ".Size"))
        written = router.run(
            f"find /overlay/upper -newer {mark} -type f -exec cat {{}} + | wc -c"
        )
        assert int(written) < size // 100
    finally:
        router.run(f"podman rmi {fresh_image} >/dev/null")


@spec(CAPABILITY, "Single firewall and single NAT", "Check the ruleset")
def test_ruleset_is_fw4_only(pod: Online, lan_host: Netns) -> None:
    del lan_host  # serving on client-a
    router = pod.router
    # fw4's table and the datapath components': einat's, the proxy's,
    # and tailscaled's once the router has been in a tailnet.
    ruleset = router.run("nft list ruleset")
    tables = set(router.run("nft list tables").splitlines())
    assert tables - tailscale_tables(ruleset).keys() == {
        "table inet fw4",
        f"table {EINAT_TABLE}",
        *(f"table {table}" for table in BACKEND.tables),
    }
    assert "netavark" not in ruleset
    assert "chain forward_podman" in ruleset
    # The zone: the LAN reaches containers, containers never reach the
    # LAN.
    assert _fetch(pod.client("client-b"), f"http://{app.ADDRESS}/") == f"{app.POD}\n"
    lan = pod.addresses("client-a")[0]
    assert pod.client("client-b").probe("tcp", lan)["address"]  # the LAN host answers
    # The same nc of the container connects where it may, the internet's
    # probe server, and not to the LAN host.
    assert app.probe(router, DIRECT_TARGET[0])["address"] == pod.wan_address
    refused = router.returncode(
        f"podman exec {app.CONTAINER} nc {lan} {PORT} </dev/null"
    )
    assert refused != 0


@spec(CAPABILITY, "Single firewall and single NAT", "Container reaches the internet")
def test_container_reaches_the_internet(pod: Online) -> None:
    seen = app.probe(pod.router, DIRECT_TARGET[0])
    assert seen["address"] == pod.wan_address
    # einat's port, not the container's own (masquerade would keep that
    # one).
    assert seen["port"] in EINAT_PORTS


@spec(CAPABILITY, "Single firewall and single NAT", "Expose a container port")
def test_a_container_port_is_exposed_on_the_wan(pod: Online) -> None:
    router = pod.router
    router.uci(
        "set firewall.web=redirect\n"
        "set firewall.web.name='web'\n"
        "set firewall.web.src='wan'\n"
        f"set firewall.web.src_dport='{EXPOSED_PORT}'\n"
        "set firewall.web.dest='podman'\n"
        f"set firewall.web.dest_ip='{app.ADDRESS}'\n"
        f"set firewall.web.dest_port='{HTTP_PORT}'\n"
        "set firewall.web.proto='tcp'",
        "firewall",
    )
    router.run("/etc/init.d/firewall reload")
    try:
        page = until(
            lambda: _fetch(
                pod.network["inet"], f"http://{pod.wan_address}:{EXPOSED_PORT}/"
            ),
            timeout=FIREWALL_TIMEOUT,
            what="the forwarded port",
        )
        assert page == f"{app.POD}\n"
    finally:
        router.run(
            "uci delete firewall.web && uci commit firewall"
            " && /etc/init.d/firewall reload"
        )


@spec(
    CAPABILITY,
    "Containers declared on the data disk and started on boot",
    "Declaration unchanged",
)
def test_unchanged_declaration_is_not_rebuilt(pod: Online) -> None:
    router = pod.router
    before = app.wait_running(router)
    since = app.started(router)
    # Restarting the service stops active Pods and re-runs the startup
    # flow asynchronously via procd; an updated start timestamp with the
    # same container ID confirms the Pod restarted without rebuilding.
    router.run(f"{app.SERVICE} restart")
    until(
        lambda: app.started(router) != since and app.running(router),
        timeout=app.START_TIMEOUT,
        what=f"{app.CONTAINER} started again",
    )
    assert app.running(router) == before


@spec(
    CAPABILITY,
    "Containers stopped with their service",
    "Stopped as it starts the containers",
)
def test_a_stop_leaves_no_pod_the_service_was_starting(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    router.run(
        f"{app.SERVICE} restart && {app.SERVICE} stop", timeout=app.START_TIMEOUT
    )
    try:
        assert not router.pids("orbyt-containers")
        assert app.running(router) is None
    finally:
        router.run(f"{app.SERVICE} start")
        app.wait_running(router)


@spec(
    CAPABILITY,
    "Containers declared on the data disk and started on boot",
    "A declaration that cannot start",
)
def test_a_declaration_that_cannot_start_keeps_no_other_down(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    # Place a Pod referencing an unreachable registry port ahead of the
    # app Pod in lexical order.
    missing = "a-missing"
    declared = f"{app.PODS}/{missing}.yaml"
    router.run(
        "printf %s"
        f" {shlex.quote(app.declaration('localhost:1/none:1', missing))}"
        f" >{declared}"
    )
    try:
        router.run(f"podman pod stop {app.POD} >/dev/null", timeout=120)
        said = router.run("orbyt-containers apply 2>&1; echo exit=$?", timeout=300)
        assert said.endswith("exit=1"), said
        assert f"orbyt-containers: {missing} did not come up" in said, said
        assert f"orbyt-containers: {app.POD} is up" in said, said
        assert app.running(router) is not None
    finally:
        router.run(f"rm -f {declared}")
        if app.running(router) is None:
            router.run(f"podman pod start {app.POD} >/dev/null", timeout=120)
            app.wait_running(router)


@spec(
    CAPABILITY,
    "A Pod replaced once its images are there",
    "A Pod pushed beside a running one",
)
def test_a_pod_pushed_leaves_the_other_running(
    pod: Online, fresh_image: str, harness_key: Path, tmp_path: Path
) -> None:
    router = pod.router
    app.wait_running(router)
    started = app.started(router)
    repository = ConfigRepository.create(tmp_path)
    repository.clear()
    repository.write_pod(PUSHED_POD, app.declaration(fresh_image, PUSHED_POD))
    encrypted = repository.directory / "pods" / f"{PUSHED_POD}.yaml.enc"
    try:
        made = repository.push(router.address, harness_key)
        assert made.returncode == 0, made.stderr
        state = f"podman pod inspect --format '{{{{.State}}}}' {PUSHED_POD}"
        assert router.run(state) == "Running"
        encrypted.unlink()
        taken = repository.push(router.address, harness_key)
        assert taken.returncode == 0, taken.stderr
        assert router.returncode(f"podman pod exists {PUSHED_POD}") != 0
        assert router.returncode(f"[ -e {app.PODS}/{PUSHED_POD}.yaml ]") != 0
        assert app.started(router) == started
    finally:
        if (
            encrypted.exists()
            or router.returncode(f"podman pod exists {PUSHED_POD}") == 0
        ):
            encrypted.unlink(missing_ok=True)
            repository.push(router.address, harness_key)


@spec(
    CAPABILITY,
    "A container restarted after the service that started it ended",
    "The Pods' service ended",
)
def test_the_network_s_dns_outlives_the_pods_service(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    # The Pods' service stops the Pods, and with the last container on
    # podman's network its DNS server goes; it starts them again, the
    # DNS server with them, and ends: procd then kills what is left in
    # the service's cgroup.
    router.run(f"{app.SERVICE} restart")
    until(
        lambda: not router.pids("orbyt-containers"),
        timeout=APPLY_TIMEOUT,
        what="orbyt-containers ended",
    )
    app.wait_running(router)
    router.run(f"podman pod stop {app.POD} >/dev/null", timeout=120)
    router.run(f"podman pod start {app.POD} >/dev/null", timeout=120)
    app.wait_running(router)
    # The network's DNS answers the Pod: its own name resolves inside
    # it.
    answer = router.run(f"podman exec {app.CONTAINER} nslookup {app.POD} {app.GATEWAY}")
    assert app.ADDRESS in answer, answer


def _shown(router: Router) -> JSONObject:
    """Return the app Pod as the containers' page shows it."""
    shown = page_answer(router, LUCI_ORBYT, "pods")
    assert shown["mounted"] is True
    (found,) = [found for found in shown["pods"] if found["name"] == app.POD]
    return found


@spec(CAPABILITY, "The Pods in the web interface", "The containers' page")
def test_the_containers_page_shows_the_running_pod(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    found = _shown(router)
    assert (found["declared"], found["state"]) == (True, "Running")
    image = router.run(
        f"podman container inspect --format '{{{{.ImageName}}}}' {app.CONTAINER}"
    )
    containers = [
        (container["name"], container["image"], container["state"])
        for container in found["containers"]
    ]
    assert containers == [(app.CONTAINER, image, "running")]
    assert found["addresses"] == [app.ADDRESS]


@spec(
    CAPABILITY,
    "The Pods in the web interface",
    "A Pod stopped and started from the page",
)
def test_a_pod_stopped_and_started_from_the_page(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    named = {"name": app.POD}
    try:
        assert page_answer(router, LUCI_ORBYT, "pod_stop", named) == {"ok": True}
        until(
            lambda: app.running(router) is None,
            timeout=app.START_TIMEOUT,
            what=f"{app.CONTAINER} stopped",
        )
        stopped = _shown(router)
        assert stopped["state"] != "Running"
        assert [container["state"] for container in stopped["containers"]] == ["exited"]
        assert page_answer(router, LUCI_ORBYT, "pod_start", named) == {"ok": True}
        app.wait_running(router)
    finally:
        if app.running(router) is None:
            router.run(f"podman pod start {app.POD} >/dev/null", timeout=120)
            app.wait_running(router)
    assert _fetch(pod.client(), f"http://{app.ADDRESS}/") == f"{app.POD}\n"
    # A Pod neither declared nor known to podman is refused, a path too.
    for operation in ("pod_start", "pod_stop", "pod_restart"):
        for name in ("../web", "missing"):
            answer = page_answer(router, LUCI_ORBYT, operation, {"name": name})
            assert answer == {"error": "pod"}, (operation, name)


@spec(CAPABILITY, "The Pods in the web interface", "A Pod restarted from the page")
def test_a_pod_restarted_from_the_page(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    before = app.started(router)
    answer = page_answer(router, LUCI_ORBYT, "pod_restart", {"name": app.POD})
    assert answer == {"ok": True}

    def started_anew() -> str:
        started = app.started(router)
        return "" if started == before else started

    until(started_anew, timeout=app.START_TIMEOUT, what=f"{app.CONTAINER} started anew")
    app.wait_running(router)
    assert _fetch(pod.client(), f"http://{app.ADDRESS}/") == f"{app.POD}\n"


@spec(
    CAPABILITY,
    "The Pods in the web interface",
    "The declarations played again from the page",
)
def test_the_declarations_played_again_from_the_page(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    try:
        router.run(f"podman pod stop {app.POD} >/dev/null")
        assert app.running(router) is None
        assert page_answer(router, LUCI_ORBYT, "pods_apply") == {"ok": True}
        until(
            lambda: not page_answer(router, LUCI_ORBYT, "pods")["applying"],
            timeout=APPLY_TIMEOUT,
            what="the declarations played",
        )
        app.wait_running(router)
    finally:
        if app.running(router) is None:
            router.run(f"podman pod start {app.POD} >/dev/null", timeout=120)
            app.wait_running(router)
    assert _fetch(pod.client(), f"http://{app.ADDRESS}/") == f"{app.POD}\n"


@spec(CAPABILITY, "The Pods in the web interface", "A Pod's logs and declaration")
def test_a_pod_s_logs_and_declaration_from_the_page(pod: Online) -> None:
    router = pod.router
    app.wait_running(router)
    # uhttpd logs nothing of a request: the line is the container's own.
    line = f"from the page test {time.time_ns()}"
    router.run(f"podman exec {app.CONTAINER} sh -c 'echo {line} >/proc/1/fd/1'")

    def shown_logs() -> str | None:
        logs = str(
            page_answer(router, LUCI_ORBYT, "pod_logs", {"name": app.POD})["logs"]
        )
        return logs if line in logs else None

    until(shown_logs, timeout=30, what="the line in the Pod's logs on the page")
    declared = page_answer(router, LUCI_ORBYT, "pod_declaration", {"name": app.POD})
    on_disk = router.run(f"cat {app.PODS}/{app.POD}.yaml")
    assert declared["declaration"].strip() == on_disk
    assert declared["options"].strip() == f"--ip={app.ADDRESS}"
    # No operation of the page takes a declaration to write.
    assert '"declaration":' not in router.run(f"ubus -v list {LUCI_ORBYT}")


@spec(
    CAPABILITY,
    "Containers declared on the data disk and started on boot",
    "Start on boot",
)
def test_pod_starts_on_boot(pod: Online) -> None:
    before = app.wait_running(pod.router)
    pod.reboot()
    after = app.wait_running(pod.router)
    assert after == before  # the same container, started again
    assert _fetch(pod.client(), f"http://{app.ADDRESS}/") == f"{app.POD}\n"


@spec(CAPABILITY, "App containers stay out of the firmware", "Check the image")
def test_no_native_apps(pod: Online) -> None:
    listed = pod.router.run("apk list --installed").splitlines()
    installed = [line.split()[0] for line in listed]
    assert "podman" in {name.rsplit("-", 2)[0] for name in installed}
    assert not [name for name in installed if name.startswith(NATIVE_APPS)]


@spec(
    CAPABILITY,
    "Reached from the LAN and the VPNs",
    "WireGuard device reaches a container",
)
def test_wireguard_reaches_the_containers(pod: Online, wireguard: WireGuard) -> None:
    del pod  # serving
    # The app's page at the Pod's own address, as the LAN fetches it.
    assert _fetch(wireguard.peer, f"http://{app.ADDRESS}/") == f"{app.POD}\n"


@spec(
    CAPABILITY,
    "Reached from the LAN and the VPNs",
    "Tailnet device reaches a container",
)
def test_tailnet_reaches_the_containers(pod: Online, tailnet: Tailnet) -> None:
    del pod  # serving
    # Through podman's network as a subnet route: the router as an exit
    # node keeps its own networks from the tailnet.
    with tailnet.serving(app.NETWORK):
        page = until(
            lambda: _fetch(tailnet.peer, f"http://{app.ADDRESS}/"),
            timeout=ROUTE_TIMEOUT,
            what="the app's page through the subnet route",
        )
    assert page == f"{app.POD}\n"


@spec(
    CAPABILITY,
    "Runtime commands that start at the same time",
    "Runtime commands at the same time",
)
def test_runtime_commands_at_the_same_time(online: Online, data_disk: Disk) -> None:
    del data_disk  # the scratch storage's place
    root = f"{STORAGE}-concurrency"
    # Through /run -> /var/run -> /tmp/run, then the changing symlink.
    runroot = "/run/concurrency/link/runroot"
    driver = scratch(AT_ONCE_DRIVER.name)
    online.router.put(AT_ONCE_DRIVER, driver)
    arguments = shlex.join([SCRATCH, root, runroot, str(AT_ONCE), str(IN_A_ROW)])
    try:
        reports = [
            online.router.run(f"sh {driver} round {arguments}", timeout=300)
            for _ in range(ROUNDS)
        ]
    finally:
        online.router.run(f"sh {driver} clean {arguments}")
    failed = [report for report in reports if not report.endswith("failed=0")]
    assert not failed, (
        f"{len(failed)} of {ROUNDS} rounds had commands fail; the first: {failed[0]}"
    )
    leaked = [report for report in reports if "left mounted: " in report]
    assert not leaked, (
        f"{len(leaked)} of {ROUNDS} rounds left mounts behind; the first: {leaked[0]}"
    )
