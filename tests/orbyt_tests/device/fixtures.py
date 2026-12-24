"""The emulated board's and router's fixtures (module-boundaries D6).

The session boots the shipped image once and snapshots it; every test
that uses ``router`` starts from that snapshot.

A PPP session does not survive a jump back to the snapshot (the ISP
would still hold the old one), and neither does a USB disk (its raw
image takes no snapshot). So a module that goes online
(r4s-ebpf-datapath D11) or plugs in the data disk (r4s-services D10)
takes the router from its snapshot once, as ``module_router``, and keeps
it for the tests that use it, which run after the module's others; a
test puts back what it changed. At the end of the module the disks come
out and the router returns to its snapshot.

In a ubsan build (toolchain-o3 D5), the kernel log is read for traps
before the snapshot erases it: after the boot, after every test that
used the router, and when a module ends.

A test must pass whatever ran before it in its module (test-hygiene D4):
``--reversed`` runs each module's tests last first, where one that needs
another before it fails.
"""

import itertools
import subprocess
from typing import TYPE_CHECKING, cast

import pytest
from labgrid import Environment
from labgrid.util.ssh import sshmanager

from orbyt_tests.device.emu import Emulator
from orbyt_tests.device.paths import HEALTH_RESULT
from orbyt_tests.device.prepare import DISK_FILE, TARGET_FILE
from orbyt_tests.device.router import Router
from orbyt_tests.device.shell import BOOT_TIMEOUT
from orbyt_tests.device.storage import Disk, initialize, wait_mounted
from orbyt_tests.device.trust import trust_keys
from orbyt_tests.device.ubsan import PROFILE as UBSAN
from orbyt_tests.device.ubsan import Functions, Traps, report
from orbyt_tests.model.poll import until

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from pathlib import Path

    from labgrid import Target

    from orbyt_tests.model.keys import Keys
    from orbyt_tests.sandbox.net import Network


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the option that turns each module's tests around."""
    parser.addoption(
        "--reversed", action="store_true", help="run each module's tests last first"
    )


def in_order[Test](
    tests: Sequence[Test], *, keeps: Callable[[Test], bool], turned: bool
) -> list[Test]:
    """Return a module's ``tests`` in the order they run.

    Those that keep the router come after the others, which may reset
    it: none may once the module keeps it (claim).
    """
    return sorted(reversed(tests) if turned else tests, key=keeps)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Put a module's tests that keep the router after its others.

    ``--reversed`` turns each module's tests around first.
    """
    turned = bool(config.getoption("reversed"))
    modules = itertools.groupby(items, key=lambda item: item.path)
    items[:] = [
        item
        for tests in [list(tests) for _, tests in modules]
        for item in in_order(
            tests,
            keeps=lambda item: "module_router" in getattr(item, "fixturenames", ()),
            turned=turned,
        )
    ]


@pytest.fixture(scope="session")
def target(emulation_dir: Path) -> Iterator[Target]:
    """Return the emulated board's labgrid target.

    emu-prepare described the target.

    labgrid's pytest plugin is off (python-style D1): this is the one
    thing the tests took from it. Its SSH connections close with the
    session.
    """
    description = emulation_dir / TARGET_FILE
    # labgrid declares Environment with attrs' classic attr.ib(), whose
    # fields carry no annotation for a type checker to read.
    environment = Environment(config_file=str(description))  # ty: ignore[unknown-argument]
    target = environment.get_target()
    if target is None:
        msg = f"{description} describes no target 'main'"
        raise LookupError(msg)
    yield target
    environment.cleanup()
    sshmanager.close_all()


@pytest.fixture(scope="session")
def emulator(
    target: Target,
    network: Network,
    emulation_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Emulator]:
    """Boot the emulated board inside ``network``.

    It boots from a fresh overlay of the shipped disk.
    """
    del network  # requested for its taps, which the emulator joins
    console_log = tmp_path_factory.mktemp("emulator") / "console.log"
    machine = Emulator(target, emulation_dir, console_log)
    machine.reset_disk()
    machine.power_on()
    yield machine
    machine.power_cut()


@pytest.fixture(scope="session")
def harness_key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Return the key the harness logs in to the router with.

    Its public half is next to it.
    """
    key = tmp_path_factory.mktemp("ssh") / "harness"
    subprocess.run(
        [
            "ssh-keygen",
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-C",
            "Orbyt tests",
            "-f",
            key,
        ],
        check=True,
    )
    return key


@pytest.fixture(scope="session")
def booted_router(
    target: Target, emulator: Emulator, release_keys: Keys | None, harness_key: Path
) -> Router:
    """Wait for the router to finish booting, then snapshot it.

    The boot ends with its health check, which finds the services up. A
    test's own runs of the health check would otherwise share the
    registered checks and the result's file with it.

    The router trusts the session's keys.

    The harness's key is authorized as well, for when root has a
    password.
    """
    router = Router(target, emulator, harness_key)
    router.wait_ready()
    until(
        lambda: router.returncode(f"[ -e {HEALTH_RESULT} ]") == 0,
        timeout=BOOT_TIMEOUT,
        what="the boot's health check over",
    )
    router.authorize()
    if release_keys is not None:
        trust_keys(router, release_keys)
    router.disconnect()
    emulator.save()
    return router


def _fail_on(traps: Traps, when: str) -> None:
    """Fail the running test (or fixture) if anything trapped since.

    The failure names each new trap of ``traps``.
    """
    if (failure := report(traps.new(), when)) is not None:
        pytest.fail(failure, pytrace=False)


@pytest.fixture(scope="session")
def ubsan_traps(
    booted_router: Router,
    profile: str,
    emulation_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Traps | None:
    """Return the watch on undefined-behavior traps in a ubsan build.

    Return None in any other build.

    A trap while the router booted fails every test that uses the
    router. Each trap names its function, read from the image's file.
    """
    if profile != UBSAN:
        return None
    functions = Functions(
        emulation_dir / DISK_FILE, tmp_path_factory.mktemp("ubsan") / "root"
    )
    traps = Traps(booted_router, functions)
    _fail_on(traps, "while the router booted")
    return traps


def claim(router: Router) -> None:
    """Fail a test that would reset a router a module keeps.

    The reset would return the router to its snapshot.

    Its reset would take what the module's fixtures set up (a dial-in, a
    Pod) from the module's later tests, which would then fail for that
    alone (test-fidelity D16).
    """
    if router.holder is not None:
        msg = (
            f"{router.holder} keeps the router for its fixtures: a test that uses"
            " them cannot reset it"
        )
        pytest.fail(msg)


@pytest.fixture
def router(booted_router: Router, ubsan_traps: Traps | None) -> Iterator[Router]:
    """Provide the router in its post-boot state; reset it afterwards.

    The emulator returns to that state.

    In a ubsan build, a trap during the test fails it, read from the
    kernel log and the console's record (Traps). A test of a router that
    its module keeps cannot use this (claim).
    """
    claim(booted_router)
    yield booted_router
    try:
        if ubsan_traps is not None:
            _fail_on(ubsan_traps, "during the test")
    finally:
        booted_router.reset()


@pytest.fixture(scope="module")
def module_router(
    request: pytest.FixtureRequest, booted_router: Router, ubsan_traps: Traps | None
) -> Iterator[Router]:
    """Provide the router from its post-boot state for a whole module.

    The emulator returns to that state afterwards.

    In a ubsan build, check_module_traps fails each test after which
    something trapped; a trap outside the tests, in a module fixture,
    fails the module's last test. Meanwhile the module holds the router
    (claim).
    """
    booted_router.reset()
    booted_router.holder = request.module.__name__
    yield booted_router
    booted_router.holder = None
    try:
        if ubsan_traps is not None:
            _fail_on(ubsan_traps, "outside the module's tests")
    finally:
        booted_router.reset()


@pytest.fixture(autouse=True)
def check_module_traps(request: pytest.FixtureRequest) -> Iterator[None]:
    """In a ubsan build, fail a module-router test if anything trapped.

    It applies to a test of a module that keeps the router.
    """
    yield
    if "module_router" in request.fixturenames:
        traps = cast("Traps | None", request.getfixturevalue("ubsan_traps"))
        if traps is not None:
            _fail_on(traps, "during the test")


@pytest.fixture(scope="module")
def data_disk(
    module_router: Router, emulator: Emulator, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Disk]:
    """Plug in a blank disk on port 1 as the data disk.

    The disk becomes the data disk with ``orbyt-data init``.
    """
    disk = Disk.blank(emulator, tmp_path_factory.mktemp("disks"), "data")
    disk.plug(1)
    try:
        if (code := initialize(module_router, disk)) != 0:
            pytest.fail(f"orbyt-data init exited {code}")
        wait_mounted(module_router)
        yield disk
    finally:
        disk.unplug()
