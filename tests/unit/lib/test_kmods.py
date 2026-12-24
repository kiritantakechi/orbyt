"""scripts/lib/kmods.sh: the kernel modules the built kernel lacks."""

from typing import TYPE_CHECKING

from orbyt_tests.model.shell import library

if TYPE_CHECKING:
    from pathlib import Path

# Kernel modules, by the symbols each names in OpenWrt's metadata.
KMODS = frozendict(
    {
        "module": "CONFIG_MODULE",
        "built-in": "CONFIG_BUILT_IN",
        "one-of-two": "CONFIG_OFF CONFIG_MODULE",
        "of-newer-kernels": "CONFIG_MODULE@ge6.12",
        # Only options with a value, which name no module.
        "options": "CONFIG_OFF=y CONFIG_ABSENT=n",
        "off": "CONFIG_OFF",
        "renamed": "CONFIG_ABSENT CONFIG_MODULE=y",
        "a-string": "CONFIG_STRING",
        "unselected": "CONFIG_OFF",
    }
)
KERNEL = """\
CONFIG_MODULE=m
CONFIG_BUILT_IN=y
# CONFIG_OFF is not set
CONFIG_STRING="y"
"""


def test_a_kmod_without_a_symbol_in_the_kernel_is_empty(tmp_path: Path) -> None:
    selected = {
        name: "y" if name in {"off", "module"} else "m"
        for name in KMODS
        if name != "unselected"
    }
    (tmp_path / "kernel").write_text(KERNEL, encoding="utf-8")
    (tmp_path / "packageinfo").write_text(
        "Package: dummy\nVersion: 1\n@@\n\n"
        + "".join(
            f"Package: kmod-{name}\nKernel-Config: {symbols}\n@@\n\n"
            for name, symbols in KMODS.items()
        ),
        encoding="utf-8",
    )
    (tmp_path / "config").write_text(
        "CONFIG_PACKAGE_dummy=y\n"
        "# CONFIG_PACKAGE_kmod-unselected is not set\n"
        + "".join(
            f"CONFIG_PACKAGE_kmod-{name}={value}\n" for name, value in selected.items()
        ),
        encoding="utf-8",
    )
    result = library(
        "kmods", 'empty_kmods "$@"', "config", "packageinfo", "kernel", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "CONFIG_PACKAGE_kmod-off=y",
        "CONFIG_PACKAGE_kmod-renamed=m",
        "CONFIG_PACKAGE_kmod-a-string=m",
    ]
