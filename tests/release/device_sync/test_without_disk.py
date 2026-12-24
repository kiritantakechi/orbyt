"""release/device-sync: a router without its data disk.

It has no local repository, and says so; it routes as ever.
"""

from typing import TYPE_CHECKING

from orbyt_tests import spec
from orbyt_tests.device.storage import MOUNT
from orbyt_tests.sandbox.topology import DIRECT_TARGET, PROXIED_TARGET, PROXY
from orbyt_tests.services.sync import LOCAL

if TYPE_CHECKING:
    from orbyt_tests.services.sync import Releases

CAPABILITY = "release/device-sync"
# A package of the build that the image does not carry.
KMOD = "kmod-dummy"


@spec(
    CAPABILITY, "Missing data disk does not affect operation", "No data disk attached"
)
def test_without_the_data_disk(without_repository: Releases) -> None:
    router = without_repository.router
    assert router.returncode(f"grep -q ' {MOUNT} ' /proc/mounts") != 0
    installed = router.run(f"apk add {KMOD} 2>&1 || true")
    assert f"{LOCAL}/current/" in installed, installed
    assert router.returncode(f"apk info -e {KMOD}") != 0
    ok, said = without_repository.sync()
    assert not ok
    assert "there is no local repository" in said
    # The router routes as ever, the proxy included.
    online = without_repository.online
    client = online.client()
    assert client.probe("tcp", DIRECT_TARGET[0])["address"] == online.wan_address
    assert client.probe("tcp", PROXIED_TARGET[0])["address"] == PROXY[0]
