"""The API of the proxy's backend, as a client of the router asks it.

honk's native API is HTTP, sing-box's own gRPC (``sing_box_api``); both
listen where the model's ``[api]`` says (``PROXY_API``), and both serve
a web UI over HTTP.
"""

import base64
import re
from typing import TYPE_CHECKING

from orbyt_tests.model import process

if TYPE_CHECKING:
    from collections.abc import Sequence

    from orbyt_tests.sandbox.net import Netns

# The backend's API in the tests, the model's api (honk's native API,
# sing-box's own): token mode, the only one the model has, on every
# address of the router; the zones' input policies leave it to the LAN.
PROXY_API_PORT = 9527
# The status proxy_api returns for no answer at all, which curl prints
# as 000.
NO_ANSWER = 0
PROXY_API_TOKEN = "orbyt-test-native-api-token-0123456789"  # noqa: S105 # the tests' own
# The name a TLS proxy would serve the API under, and its page's
# origin.
PROXIED_HOST = "proxy.example"
PROXIED_ORIGIN = f"https://{PROXIED_HOST}"
PROXY_API = f"""
[api]
listen = "0.0.0.0:{PROXY_API_PORT}"
secret = "{PROXY_API_TOKEN}"
ui = true
allowed_hosts = ["{PROXIED_HOST}"]
"""


def proxy_api(
    source: Netns,
    address: str,
    path: str,
    *,
    token: str | None = PROXY_API_TOKEN,
    options: Sequence[str] = (),
) -> tuple[int, str]:
    """Ask the backend's API at ``address`` from ``source`` over HTTP.

    ``address`` is the router's; ``options`` are curl's, such as a
    request's headers.
    Return the HTTP status and the body; the status is NO_ANSWER when
    no answer came at all.
    """
    header = () if token is None else ("-H", f"Authorization: Bearer {token}")
    # curl fails without an answer, and prints the status 000 then. It
    # takes the encodings a browser takes: honk stores its web UI
    # compressed.
    result = process.result(
        *source.argv(
            "curl",
            *("-s", "--compressed", "-m", "10", "-w", "\\n%{http_code}"),
            *header,
            *options,
            f"http://{address}:{PROXY_API_PORT}{path}",
        )
    )
    body, _, status = result.stdout.rpartition("\n")
    return int(status), body


# sing-box's API (sing-box-backend D8) is gRPC, which a page calls as
# gRPC-Web; its text form carries the frames base64-encoded. A method
# without an argument takes an empty message, a frame of five zero
# bytes; a trailer frame's flags have the high bit.
SING_BOX_API = "daemon.StartedService"
EMPTY_MESSAGE = base64.b64encode(bytes(5)).decode()
TRAILER = 0x80
# The gRPC statuses the tests expect.
GRPC_OK = 0
GRPC_UNAUTHENTICATED = 16


def sing_box_api(
    source: Netns, address: str, method: str, *, token: str | None = PROXY_API_TOKEN
) -> tuple[int | None, bytes]:
    """Call ``method`` of sing-box's API at ``address`` from ``source``.

    ``address`` is the router's, and the method takes no argument.
    Return the gRPC status and the answer's message; the status is None
    when no answer came at all.
    """
    header = () if token is None else ("-H", f"Authorization: Bearer {token}")
    result = process.result(
        *source.argv(
            "curl",
            *("-s", "-i", "-m", "10", *header),
            *("-H", "Content-Type: application/grpc-web-text", "-H", "X-Grpc-Web: 1"),
            *("--data-raw", EMPTY_MESSAGE),
            f"http://{address}:{PROXY_API_PORT}/{SING_BOX_API}/{method}",
        )
    )
    if result.returncode != 0:
        return None, b""
    head, body = re.split(r"\r?\n\r?\n", result.stdout, maxsplit=1)
    # Each frame is base64 of its own, padded: a run up to its padding.
    runs = re.findall(r"[^=]+=*", body.strip())
    data = b"".join(base64.b64decode(run) for run in runs)
    # A failure without a message has its status among the headers.
    trailer, message = head, b""
    while data:
        flags, length = data[0], int.from_bytes(data[1:5])
        frame, data = data[5 : 5 + length], data[5 + length :]
        if flags & TRAILER:
            trailer = frame.decode()
        else:
            message += frame
    status = re.search(r"(?im)^grpc-status:\s*(\d+)", trailer)
    if status is None:
        msg = f"no gRPC status in {result.stdout!r}"
        raise LookupError(msg)
    return int(status[1]), message
