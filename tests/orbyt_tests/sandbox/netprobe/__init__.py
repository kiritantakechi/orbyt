"""Network probe server and clients executed inside sandbox namespaces.

Invoked via ``python -m orbyt_tests.sandbox.netprobe <command>``
(``__main__``). ``serve`` runs in ``inet`` and reports flow metadata
(``server``). All other subcommands run as clients and emit one JSON
object covering transport probes (``client``), DNS queries (``dns``),
link-layer and discovery protocols (``link``, ``discovery``), and the
web terminal session stream (``terminal``).
"""

# Probe server ports: flow-metadata responder (TCP/UDP), HTTP mirror,
# and bulk TCP stream generator.
PORT = 8007
HTTP_PORT = 80
BULK_PORT = 8008
# Default per-probe response timeout in seconds.
TIMEOUT = 5.0

# JSON object emitted by a probe subcommand.
type Seen = dict[str, object]
