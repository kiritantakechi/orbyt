"""netprobe's command line: ``serve``, or one probe printing JSON."""

import argparse
import asyncio
import json
import sys
from typing import TYPE_CHECKING, Any, NamedTuple

from orbyt_tests.sandbox.netprobe import HTTP_PORT, PORT, TIMEOUT, Seen
from orbyt_tests.sandbox.netprobe.client import (
    connect,
    download,
    esp,
    flows,
    greeting,
    listen,
    mptcp,
    send,
    tcp,
    tls,
    udp,
)
from orbyt_tests.sandbox.netprobe.discovery import mdns, wsd
from orbyt_tests.sandbox.netprobe.dns import resolve
from orbyt_tests.sandbox.netprobe.link import inject, solicit_prefix, solicit_router
from orbyt_tests.sandbox.netprobe.server import serve
from orbyt_tests.sandbox.netprobe.terminal import (
    TERMINAL_TIMEOUT,
    WebInterface,
    terminal,
)

if TYPE_CHECKING:
    from collections.abc import Callable

# A command line argument: its name or flag, and the keywords of
# add_argument, which takes them as Any: a type, a default, an action.
type Argument = tuple[str, dict[str, Any]]


class Command(NamedTuple):
    """A command: its name, what runs it, and its arguments."""

    name: str
    run: Callable[[argparse.Namespace], Seen | None]
    arguments: tuple[Argument, ...]


HOST: Argument = ("host", {})
INTERFACE: Argument = ("interface", {})
OWN_PORT: Argument = ("--port", {"type": int, "default": PORT})
ANY_PORT: Argument = ("--port", {"type": int, "required": True})
BIND: Argument = ("--bind", {"default": ""})
WAIT: Argument = ("--timeout", {"type": float, "default": TIMEOUT})
COMMANDS = (
    Command("serve", lambda a: asyncio.run(serve(a.port)), (OWN_PORT,)),
    Command("tcp", lambda a: tcp(a.host, a.port), (HOST, OWN_PORT)),
    Command("mptcp", lambda a: mptcp(a.host, a.port), (HOST, OWN_PORT)),
    Command(
        "download",
        lambda a: download(a.host, a.bytes, bind=a.bind),
        (HOST, ("--bytes", {"type": int, "required": True}), BIND),
    ),
    Command("connect", lambda a: connect(a.host, a.port), (HOST, ANY_PORT)),
    Command("greeting", lambda a: greeting(a.host, a.port), (HOST, ANY_PORT)),
    Command(
        "tls",
        lambda a: tls(a.host, a.port, name=a.name, root=a.root, path=a.path),
        (
            HOST,
            ("--port", {"type": int, "default": 443}),
            ("--name", {"required": True}),
            ("--root", {"required": True}),
            ("--path", {"default": "/"}),
        ),
    ),
    Command(
        "udp",
        lambda a: udp(a.host, a.port, source_port=a.source_port, big=a.big),
        (
            HOST,
            OWN_PORT,
            ("--source-port", {"type": int, "default": 0}),
            ("--big", {"action": "store_true"}),
        ),
    ),
    Command(
        "flows",
        lambda a: flows(
            a.host,
            a.port,
            rate=a.rate,
            seconds=a.seconds,
            bind=a.bind,
            sources=a.sources,
            size=a.size,
        ),
        (
            HOST,
            OWN_PORT,
            ("--rate", {"type": float, "required": True}),
            ("--seconds", {"type": float, "required": True}),
            BIND,
            ("--sources", {"type": int, "default": 0}),
            ("--size", {"type": int, "default": 0}),
        ),
    ),
    Command(
        "esp",
        lambda a: esp(a.host, a.spi),
        (HOST, ("--spi", {"type": lambda value: int(value, 0), "default": 0x1000})),
    ),
    Command(
        "send",
        lambda a: send(a.host, a.port, a.payload, bind=a.bind, count=a.count),
        (
            HOST,
            OWN_PORT,
            ("--payload", {"default": "hello"}),
            BIND,
            ("--count", {"type": int, "default": 1}),
        ),
    ),
    Command(
        "listen",
        lambda a: listen(a.port, ipv6=a.ipv6, timeout=a.timeout),
        (
            ANY_PORT,
            ("--ipv6", {"action": "store_true"}),
            ("--timeout", {"type": float, "default": TIMEOUT * 6}),
        ),
    ),
    Command(
        "resolve",
        lambda a: resolve(a.name, a.server, a.type, port=a.port, tcp=a.tcp),
        (
            ("name", {}),
            ("--server", {"required": True}),
            ("--port", {"type": int, "default": 53}),
            ("--type", {"default": "A"}),
            ("--tcp", {"action": "store_true"}),
        ),
    ),
    Command("solicit-prefix", lambda a: solicit_prefix(a.interface), (INTERFACE,)),
    Command("solicit-router", lambda a: solicit_router(a.interface), (INTERFACE,)),
    Command(
        "inject",
        lambda a: inject(a.interface, a.mac, a.source, a.destination, a.port),
        (
            INTERFACE,
            ("--mac", {"required": True}),
            ("--source", {"required": True}),
            ("--destination", {"required": True}),
            ANY_PORT,
        ),
    ),
    Command(
        "terminal",
        lambda a: terminal(
            WebInterface(a.host, a.port),
            a.type or (),
            a.until,
            hold=a.hold,
            timeout=a.timeout,
        ),
        (
            HOST,
            ("--port", {"type": int, "default": HTTP_PORT}),
            ("--type", {"nargs": 2, "action": "append", "metavar": ("AFTER", "LINE")}),
            ("--until", {"required": True}),
            ("--hold", {"action": "store_true"}),
            ("--timeout", {"type": float, "default": TERMINAL_TIMEOUT}),
        ),
    ),
    Command(
        "mdns",
        lambda a: mdns(a.interface, a.name, a.type, timeout=a.timeout),
        (INTERFACE, ("name", {}), ("--type", {"default": "A"}), WAIT),
    ),
    Command(
        "wsd",
        lambda a: wsd(a.interface, a.types, timeout=a.timeout),
        (INTERFACE, ("--types", {"default": "wsdp:Device"}), WAIT),
    ),
)


def main() -> None:
    """Run the command the arguments name; print what it returns."""
    parser = argparse.ArgumentParser(
        prog="netprobe", description=__doc__.splitlines()[0]
    )
    commands = parser.add_subparsers(required=True)
    for command in COMMANDS:
        subparser = commands.add_parser(command.name)
        for flag, options in command.arguments:
            subparser.add_argument(flag, **options)
        subparser.set_defaults(run=command.run)
    args = parser.parse_args()
    if (seen := args.run(args)) is not None:
        json.dump(seen, sys.stdout)


if __name__ == "__main__":
    main()
