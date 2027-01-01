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
    http,
    listen,
    mptcp,
    send,
    stun,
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
    from collections.abc import Callable, Mapping

# CLI argument specification: positional name or flag plus keyword
# options forwarded to ArgumentParser.add_argument.
type Argument = tuple[str, Mapping[str, Any]]


class Command(NamedTuple):
    """Subcommand entry: name, handler, and argument definitions."""

    name: str
    run: Callable[[argparse.Namespace], Seen | None]
    arguments: tuple[Argument, ...]


NO_OPTIONS: frozendict[str, Any] = frozendict()
HOST: Argument = ("host", NO_OPTIONS)
INTERFACE: Argument = ("interface", NO_OPTIONS)
OWN_PORT: Argument = ("--port", frozendict({"type": int, "default": PORT}))
ANY_PORT: Argument = ("--port", frozendict({"type": int, "required": True}))
BIND: Argument = ("--bind", frozendict({"default": ""}))
WAIT: Argument = ("--timeout", frozendict({"type": float, "default": TIMEOUT}))
COMMANDS = (
    Command("serve", lambda a: asyncio.run(serve(a.port)), (OWN_PORT,)),
    Command("tcp", lambda a: tcp(a.host, a.port), (HOST, OWN_PORT)),
    Command("mptcp", lambda a: mptcp(a.host, a.port), (HOST, OWN_PORT)),
    Command(
        "download",
        lambda a: download(a.host, a.bytes, bind=a.bind),
        (HOST, ("--bytes", frozendict({"type": int, "required": True})), BIND),
    ),
    Command("connect", lambda a: connect(a.host, a.port), (HOST, ANY_PORT)),
    Command("greeting", lambda a: greeting(a.host, a.port), (HOST, ANY_PORT)),
    Command(
        "http",
        lambda a: http(a.host, a.port, name=a.name),
        (
            HOST,
            ("--port", frozendict({"type": int, "default": HTTP_PORT})),
            ("--name", frozendict({"required": True})),
        ),
    ),
    Command(
        "tls",
        lambda a: tls(a.host, a.port, name=a.name, root=a.root, path=a.path),
        (
            HOST,
            ("--port", frozendict({"type": int, "default": 443})),
            ("--name", frozendict({"required": True})),
            ("--root", frozendict({"required": True})),
            ("--path", frozendict({"default": "/"})),
        ),
    ),
    Command("stun", lambda a: stun(a.host, a.port), (HOST, ANY_PORT)),
    Command(
        "udp",
        lambda a: udp(a.host, a.port, source_port=a.source_port, big=a.big),
        (
            HOST,
            OWN_PORT,
            ("--source-port", frozendict({"type": int, "default": 0})),
            ("--big", frozendict({"action": "store_true"})),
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
            ("--rate", frozendict({"type": float, "required": True})),
            ("--seconds", frozendict({"type": float, "required": True})),
            BIND,
            ("--sources", frozendict({"type": int, "default": 0})),
            ("--size", frozendict({"type": int, "default": 0})),
        ),
    ),
    Command(
        "esp",
        lambda a: esp(a.host, a.spi),
        (
            HOST,
            (
                "--spi",
                frozendict({"type": lambda value: int(value, 0), "default": 0x1000}),
            ),
        ),
    ),
    Command(
        "send",
        lambda a: send(a.host, a.port, a.payload, bind=a.bind, count=a.count),
        (
            HOST,
            OWN_PORT,
            ("--payload", frozendict({"default": "hello"})),
            BIND,
            ("--count", frozendict({"type": int, "default": 1})),
        ),
    ),
    Command(
        "listen",
        lambda a: listen(a.port, ipv6=a.ipv6, timeout=a.timeout),
        (
            ANY_PORT,
            ("--ipv6", frozendict({"action": "store_true"})),
            ("--timeout", frozendict({"type": float, "default": TIMEOUT * 6})),
        ),
    ),
    Command(
        "resolve",
        lambda a: resolve(a.name, a.server, a.type, port=a.port, tcp=a.tcp),
        (
            ("name", NO_OPTIONS),
            ("--server", frozendict({"required": True})),
            ("--port", frozendict({"type": int, "default": 53})),
            ("--type", frozendict({"default": "A"})),
            ("--tcp", frozendict({"action": "store_true"})),
        ),
    ),
    Command("solicit-prefix", lambda a: solicit_prefix(a.interface), (INTERFACE,)),
    Command("solicit-router", lambda a: solicit_router(a.interface), (INTERFACE,)),
    Command(
        "inject",
        lambda a: inject(a.interface, a.mac, a.source, a.destination, a.port),
        (
            INTERFACE,
            ("--mac", frozendict({"required": True})),
            ("--source", frozendict({"required": True})),
            ("--destination", frozendict({"required": True})),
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
            ("--port", frozendict({"type": int, "default": HTTP_PORT})),
            (
                "--type",
                frozendict(
                    {"nargs": 2, "action": "append", "metavar": ("AFTER", "LINE")}
                ),
            ),
            ("--until", frozendict({"required": True})),
            ("--hold", frozendict({"action": "store_true"})),
            ("--timeout", frozendict({"type": float, "default": TERMINAL_TIMEOUT})),
        ),
    ),
    Command(
        "mdns",
        lambda a: mdns(a.interface, a.name, a.type, timeout=a.timeout),
        (
            INTERFACE,
            ("name", NO_OPTIONS),
            ("--type", frozendict({"default": "A"})),
            WAIT,
        ),
    ),
    Command(
        "wsd",
        lambda a: wsd(a.interface, a.types, timeout=a.timeout),
        (INTERFACE, ("--types", frozendict({"default": "wsdp:Device"})), WAIT),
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
