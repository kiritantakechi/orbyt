"""A stand-in for a router with Tailscale, in a directory.

``orbyt-tailscale``'s programs, init scripts and ucode modules and the
backend of LuCI's Tailscale page run as they are, in copies whose paths
lead below the stand-in's root: UCI, certificates and ``/proc`` are
files there. ucode, its uci and openssl are the host's own; ubus,
procd's functions and the router's commands are what this module holds,
and ``Tailscaled`` answers on the LocalAPI's socket.
"""

import json
import os
import shutil
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingMixIn, UnixStreamServer
from typing import TYPE_CHECKING, Any, Self, cast, override

from orbyt_tests.model import process
from orbyt_tests.model.fake_router import ROUTER_PATH, RouterFiles, program
from orbyt_tests.model.repository import FEED_DIR

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Generator

    from orbyt_tests.model.data import JSONObject

TAILSCALE = FEED_DIR / "utils/orbyt-tailscale/files"
PAGE = FEED_DIR / "luci/luci-lib-page/ucode"
APP = FEED_DIR / "luci/luci-app-tailscale/ucode/tailscale"
MODULES = "usr/share/ucode"
LOCALAPI = f"{MODULES}/tailscale/localapi.uc"
SOCKET = "/var/run/tailscale/tailscaled.sock"
DIRECTORIES = ("etc/ssl/acme", "proc/net", "ubus", "var/run")
# ucode's module ubus: it notes what each method was last called with,
# and answers with the file of the method's name, if there is one.
UBUS = """\
import { readfile, rename, writefile } from 'fs';
let files = getenv('ROUTER') + '/ubus';
export function connect() {
    return {
        call: (object, method, args) => {
            let name = `${files}/${object}.${method}`;
            writefile(`${name}.new`, sprintf('%J', args));
            rename(`${name}.new`, `${name}.called`);
            return json(readfile(name) ?? 'null');
        },
        disconnect: () => true,
        error: () => readfile(`${files}/error`)
    };
}
"""
# What an init script tells procd, and with which words, in the file
# procd: a restart stops the service first, a reload does not.
RC_COMMON = """\
#!/bin/sh
for name in procd_open_instance procd_set_param procd_add_jail procd_open_data \\
    json_add_array json_add_object json_add_string json_close_object \\
    json_close_array procd_close_data procd_close_instance; do
    eval "${name}() { echo ${name} \\"\\$*\\" >>${ROUTER:?}/procd; }"
done
: >"${ROUTER}/procd"
. "$1"
[ "$2" = reload ] || stop_service
[ "$2" = stop ] || start_service
"""
# What stands in for the router's commands: logger says on stderr what
# it would log, and logd has nothing.
COMMANDS = frozendict(
    {
        "etc/rc.common": RC_COMMON,
        "bin/logger": '#!/bin/sh\nshift 3\nprintf "%s\\n" "$*" >&2\n',
        "bin/logread": "#!/bin/sh\n",
    }
)
# A socket's line in /proc/net: its port, state and inode.
SOCKET_LINE = "  0: 00000000:{:04X} 00000000:0000 {} 0:0 0:0 0 0 0 {} 1 0 0\n"
ESTABLISHED = "01"
UNCONNECTED = "07"
LISTENING = "0A"


@dataclass(frozen=True, slots=True)
class Router(RouterFiles):
    """A router with ``orbyt-tailscale`` and its page's backend."""

    @classmethod
    def create(cls, root: Path) -> Self:
        """Make in ``root`` a router as it ships, no tailscaled up."""
        router = cls(root)
        for name in DIRECTORIES:
            (root / name).mkdir(parents=True)
        shutil.copytree(TAILSCALE, root, dirs_exist_ok=True)
        shutil.copytree(PAGE, root / MODULES / "luci")
        shutil.copytree(APP, root / MODULES / "luci/tailscale")
        for path in (*(root / "etc/init.d").iterdir(), *(root / "usr").rglob("*")):
            if path.is_file():
                router._relocate(path)
        router.write(f"{MODULES}/ubus.uc", UBUS)
        for name, script in COMMANDS.items():
            router.command(name, script)
        ucode = program("ucode")
        libraries = (ucode.parents[1] / "lib/ucode/*.so", root / MODULES / "*.uc")
        options = " ".join(f"-L '{library}'" for library in libraries)
        router.command("usr/bin/ucode", f'#!/bin/sh\nexec {ucode} {options} "$@"\n')
        return router

    def _relocate(self, path: Path) -> None:
        """Have the program or module ``path`` run below the root.

        What it makes for derper's group is for the tests' own, which
        their user can give files to.
        """
        text = self._located(path.read_text(encoding="utf-8"))
        text = text.replace("GROUP = 'derper'", f"GROUP = {os.getgid()}")
        path.write_text(text, encoding="utf-8")

    def _located(self, code: str) -> str:
        """Return ``code`` with the router's paths below the root."""
        return ROUTER_PATH.sub(f"{self.root}/", code).replace(
            "cursor()", f"cursor('{self.root}/etc/config')"
        )

    def command(self, name: str, script: str) -> None:
        """Write the program ``name``."""
        self.write(name, script)
        (self.root / name).chmod(0o755)

    def configure(self, **options: str) -> None:
        """Change ``options`` of ``/etc/config/derper``."""
        name = "etc/config/derper"
        text = self.read(name).rstrip("\n") + "\n"
        # The last of an option's lines counts.
        lines = [f"\toption {option} '{value}'\n" for option, value in options.items()]
        self.write(name, text + "".join(lines))

    def listen(
        self, proto: str, port: int, holder: str | None, state: str | None = None
    ) -> None:
        """Have ``holder``, None for the kernel, bind ``port``."""
        inode = 10_000 + port
        state = state or (UNCONNECTED if proto.startswith("udp") else LISTENING)
        with (self.root / "proc/net" / proto).open("a", encoding="utf-8") as table:
            table.write(SOCKET_LINE.format(port, state, inode))
        if holder is not None:
            self.write(f"proc/{port}/comm", f"{holder}\n")
            descriptor = self.root / f"proc/{port}/fd/3"
            descriptor.parent.mkdir(exist_ok=True)
            descriptor.symlink_to(f"socket:[{inode}]")

    @property
    def environment(self) -> dict[str, str]:
        """The environment of a program on the router."""
        path = f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}"
        return {**os.environ, "PATH": path, "ROUTER": str(self.root)}

    def result(self, name: str, *args: str) -> subprocess.CompletedProcess[str]:
        """Run the program ``name``; return its result."""
        return process.result(self.root / name, *args, env=self.environment)

    def evaluate(self, code: str) -> Any:  # noqa: ANN401 # decoded JSON
        """Return the value that ucode's ``code`` prints as JSON."""
        ucode = self.root / "usr/bin/ucode"
        return json.loads(
            process.run(ucode, "-e", self._located(code), env=self.environment)
        )

    def page(self, module: str, operation: str, **args: object) -> JSONObject:
        """Return what the page's backend answers ``operation``."""
        return self.evaluate(
            f"import {{ methods }} from 'luci.tailscale.{module}';"
            f"printf('%J', methods.{operation}.call({{ args: {json.dumps(args)} }}));"
        )


class LocalAPI(BaseHTTPRequestHandler):
    """The part of tailscaled's LocalAPI that the router uses."""

    @property
    def tailscaled(self) -> Tailscaled:
        """The daemon that answers."""
        return cast("Tailscaled", self.server)

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Say nothing."""

    def do_GET(self) -> None:
        """Answer with what the daemon says at the endpoint."""
        self._answer(200, self.tailscaled.says[self._endpoint])

    def do_POST(self) -> None:
        """Note what is asked for."""
        self._note()

    def do_PATCH(self) -> None:
        """Note which preferences are to change."""
        self._note()

    @property
    def _endpoint(self) -> str:
        return self.path.removeprefix("/localapi/v0/")

    def _note(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.tailscaled.asked.append(
            (self.command, self._endpoint, json.loads(body) if body else None)
        )
        if self.tailscaled.refusal is None:
            self._answer(200, {})
        else:
            self._answer(400, {"Error": self.tailscaled.refusal})

    def _answer(self, status: int, body: JSONObject) -> None:
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


class Tailscaled(ThreadingMixIn, UnixStreamServer):
    """A tailscaled that says and does what a test has it."""

    daemon_threads = True

    def __init__(self, path: Path) -> None:
        """Listen at ``path``, a node that is not logged in."""
        super().__init__(str(path), LocalAPI)
        # What it answers, by endpoint.
        self.says: dict[str, JSONObject] = {
            "status": {"BackendState": "NeedsLogin"},
            "prefs": {},
            "debug-peer-relay-sessions": {"UDPPort": None},
        }
        # What it was asked to do, and with which body.
        self.asked: list[tuple[str, str, JSONObject | None]] = []
        # Why it refuses that, None while it does not.
        self.refusal: str | None = None

    @property
    def relay_port(self) -> int | None:
        """The port its Peer Relay listens on, None for none."""
        return cast("int | None", self.says["debug-peer-relay-sessions"]["UDPPort"])

    @relay_port.setter
    def relay_port(self, port: int | None) -> None:
        self.says["debug-peer-relay-sessions"] = {"UDPPort": port}

    @classmethod
    @contextmanager
    def running(cls, router: Router) -> Generator[Self]:
        """Have ``router`` run a tailscaled, for the context."""
        # A socket's path has 107 characters at most, which one below
        # the root may exceed: it is in a directory of its own.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tailscaled.sock"
            with cls(path) as server:
                module = router.read(LOCALAPI)
                router.write(
                    LOCALAPI, module.replace(f"{router.root}{SOCKET}", str(path))
                )
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    yield server
                finally:
                    server.shutdown()
                    router.write(LOCALAPI, module)
