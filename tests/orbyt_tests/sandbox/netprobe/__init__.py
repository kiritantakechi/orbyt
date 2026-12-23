"""netprobe: the probes the tests run inside the sandbox's namespaces.

(r4s-ebpf-datapath D11)

``python -m orbyt_tests.sandbox.netprobe <command>`` is one of them
(``__main__``). ``serve`` runs on the emulated internet and reports what
it sees of a flow (``server``). Every other command is a client and
prints one JSON object: of the server and of any other (``client``), of
a DNS server (``dns``), of what answers on a link (``link``,
``discovery``), and of the web interface's terminal (``terminal``).
"""

# The ports of the probes' server: its report's, over TCP and UDP, the
# same over HTTP, and its downloads'.
PORT = 8007
HTTP_PORT = 80
BULK_PORT = 8008
# How long a probe waits for an answer.
TIMEOUT = 5.0

# What a probe saw: the JSON object it prints.
type Seen = dict[str, object]
