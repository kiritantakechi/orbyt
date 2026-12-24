"""The wait for the web server on its new certificate.

(orbyt_tests.services.certs)

A reload on another certificate starts the server anew: the wait takes
no answer of the old server's and no refused connection for an answer.
"""

import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

from orbyt_tests.device.procd import Instance
from orbyt_tests.model import poll
from orbyt_tests.services import certs
from orbyt_tests.services.certs import Certs

if TYPE_CHECKING:
    import pytest

    from orbyt_tests.services.online import Online

SERVER = "/usr/sbin/uhttpd"
# The server before the reload, gone during it, and anew on the links.
OLD = Instance(
    pid=100,
    command=(SERVER, "-C", "/etc/uhttpd.crt"),
    respawns=0,
    respawning=True,
    jailed=False,
)
ENDED = Instance(
    pid=None,
    command=(SERVER, "-C", certs.FULLCHAIN),
    respawns=0,
    respawning=True,
    jailed=False,
)
NEW = Instance(
    pid=200,
    command=(SERVER, "-C", certs.FULLCHAIN),
    respawns=0,
    respawning=True,
    jailed=False,
)
REFUSED = subprocess.CalledProcessError(7, "curl")
FORBIDDEN = 403


def test_the_wait_ends_on_the_new_server_s_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listed = iter((OLD, ENDED, NEW, NEW))
    asked: list[str] = []
    router = SimpleNamespace(
        instances=lambda service: asked.append(service) or {"instance1": next(listed)}
    )
    # The new server refuses a connection before it listens.
    answers = iter((REFUSED, FORBIDDEN))
    gets: list[int] = []

    def http(_: Certs) -> int:
        gets.append(len(asked))
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(Certs, "router", property(lambda _: router))
    monkeypatch.setattr(Certs, "http", http)
    monkeypatch.setattr(poll.time, "sleep", lambda _: None)
    # The wait asks the router and the web server alone, both stood in.
    held = Certs(cast("Online", object()), Path(), Path(), (), (0, {}), ())
    assert held.wait_answering() == FORBIDDEN
    assert asked == [certs.WEB_SERVICE] * 4
    # No request went to the old server, or while none ran.
    assert gets == [3, 4]
