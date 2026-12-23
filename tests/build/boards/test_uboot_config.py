"""build/boards: U-Boot configured without asking."""

import os
import shutil
import signal
import subprocess
from typing import TYPE_CHECKING

import pytest

from orbyt_tests import spec
from orbyt_tests.model.builds import build_dirs

if TYPE_CHECKING:
    from pathlib import Path

CAPABILITY = "build/boards"
# Fragments on the emulator's defconfig, which keeps the environment in
# flash: the first brings up the second environment copy, whose flash
# address is a number without a default, and the second sets it
# (uboot-config-merge D3).
QUESTION_FRAGMENT = "orbyt-question.config"
ANSWER_FRAGMENT = "orbyt-answer.config"
ANSWER = "0x40000"
CONFIGURE_SECONDS = 60


def _configure(source: Path, *targets: str) -> dict[str, str]:
    """Run U-Boot's ``make targets`` on ``source``; return its .config.

    Return the values of the resulting .config.

    It runs in the build environment, which has U-Boot's host tools. A
    step that asks writes its question for ever, so its output goes
    nowhere.
    """
    command = f"make -C {source} {' '.join(targets)}"
    step = subprocess.Popen(
        ["orbyt-test-fhs", "-c", command],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        step.wait(timeout=CONFIGURE_SECONDS)
    except subprocess.TimeoutExpired:
        os.killpg(step.pid, signal.SIGKILL)
        step.wait()
        pytest.fail(f"{command} was still asking after {CONFIGURE_SECONDS} s")
    assert step.returncode == 0, command
    lines = (source / ".config").read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if line.startswith("CONFIG_"))


@pytest.mark.build_tree
@spec(
    CAPABILITY,
    "U-Boot configured without asking",
    "A fragment leaves a question for the next",
)
def test_a_fragment_s_question_is_settled(build_output: Path, tmp_path: Path) -> None:
    # The emulator's U-Boot as the build configured it.
    (built,) = (
        built
        for build_dir in build_dirs(build_output)
        for built in build_dir.glob("u-boot-orbyt-qemu/u-boot-*")
    )
    source = tmp_path / "u-boot"
    shutil.copytree(
        built,
        source,
        symlinks=True,
        ignore=shutil.ignore_patterns("*.o", "*.a", ".*.cmd"),
    )
    (source / "board" / QUESTION_FRAGMENT).write_text(
        "CONFIG_ENV_REDUNDANT=y\n", encoding="utf-8"
    )
    (source / "board" / ANSWER_FRAGMENT).write_text(
        f"CONFIG_ENV_ADDR_REDUND={ANSWER}\n", encoding="utf-8"
    )
    # Left to no later fragment, the address is zero, as in Linux, and
    # the oldconfig after include/u-boot.mk's own changes asks nothing
    # either.
    values = _configure(source, "qemu_arm64_defconfig", QUESTION_FRAGMENT)
    assert values["CONFIG_ENV_REDUNDANT"] == "y"
    assert values["CONFIG_ENV_ADDR_REDUND"] == "0x0"
    assert _configure(source, "oldconfig") == values
    # A later fragment sets it.
    values = _configure(
        source, "qemu_arm64_defconfig", QUESTION_FRAGMENT, ANSWER_FRAGMENT
    )
    assert values["CONFIG_ENV_ADDR_REDUND"] == ANSWER
