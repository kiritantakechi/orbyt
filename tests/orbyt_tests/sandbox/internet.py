"""The emulated internet's servers.

(r4s-services D10, r4s-release-pipeline D7)

inet also serves a container registry (distribution), a tailnet's
control server (headscale, with its embedded DERP relay), an ACME
certificate authority (Pebble) and stand-ins for GitHub's Releases API
(orbyt_tests.sandbox.releases_api) and for Cloudflare's
(orbyt_tests.sandbox.cloudflare_api), all over TLS with a certificate
of the sandbox's test CA, Cloudflare's DNS for the stand-in's zone
(orbyt_tests.sandbox.cloudflare_dns), and Cloudflare's edge as far as a
tunnel's dial (orbyt_tests.sandbox.cloudflare_edge). ``configure``
writes their configuration, the CA, and the sandbox's own hosts file,
which names them for the processes of the sandbox (the router resolves
them over DNS like any other name).
"""

import json
from datetime import timedelta
from typing import TYPE_CHECKING

from orbyt_tests.sandbox import pki

if TYPE_CHECKING:
    from orbyt_tests.sandbox.layout import Layout

REGISTRY = ("registry.example.net", "203.0.113.30")
HEADSCALE = ("headscale.example.net", "203.0.113.40")
RELEASES = ("releases.example.net", "203.0.113.50")
TAILNET = ("100.64.0.0/10", "fd7a:115c:a1e0::/48")
WG_PEER = ("203.0.113.60", "2001:db8:ffff::60")
TS_PEER = ("203.0.113.70", "2001:db8:ffff::70")
CLOUDFLARE = ("api.cloudflare.com", "203.0.113.80")
# The zone of the stand-in's account, and the name server that answers
# for it from the account's records: the ISP's resolver forwards the
# zone there.
CLOUDFLARE_ZONE = "example.com"
CLOUDFLARE_NS = "203.0.113.81"
# Cloudflare's edge as its DNS names it to a tunnel's connector: the
# SRV records the connector asks for, their two targets and the port
# (orbyt_tests.sandbox.cloudflare_edge).
CLOUDFLARE_EDGE_SERVICE = "_v2-origintunneld._tcp.argotunnel.com"
CLOUDFLARE_EDGE = (
    ("region1.v2.argotunnel.com", "203.0.113.100"),
    ("region2.v2.argotunnel.com", "203.0.113.101"),
)
CLOUDFLARE_EDGE_PORT = 7844
# Pebble: its ACME directory, and the management interface that gives
# the root it issues under. Its certificates last six days, as Let's
# Encrypt's short-lived ones do: one is due for renewal, by the renewal
# information Pebble gives, well within the sandbox CA's own validity,
# which the router must still trust then to reach Pebble. Pebble takes
# their life from its default profile.
ACME = ("acme.example.net", "203.0.113.90")
ACME_DIRECTORY = f"https://{ACME[0]}/dir"
ACME_MANAGEMENT_PORT = 15000
ACME_VALIDITY = timedelta(days=6)
SERVERS = (REGISTRY, HEADSCALE, RELEASES, CLOUDFLARE, ACME)


def configure(layout: Layout) -> pki.PKI:
    """Write the CA, hosts file and server configuration."""
    certificates = pki.issue(
        layout.pki.directory,
        [name for name, _ in SERVERS],
        [address for _, address in SERVERS],
    )
    inet = layout.inet
    inet.mkdir(parents=True, exist_ok=True)
    (layout.etc / "hosts").write_text(
        "127.0.0.1 localhost\n::1 localhost\n"
        + "".join(f"{address} {name}\n" for name, address in SERVERS),
        encoding="utf-8",
    )
    # JSON is YAML too: both servers read YAML configuration files.
    registry = {
        "version": 0.1,
        "log": {"level": "warn"},
        "storage": {"filesystem": {"rootdirectory": str(inet / "registry")}},
        "http": {
            "addr": f"{REGISTRY[1]}:443",
            "tls": {
                "certificate": str(certificates.certificate),
                "key": str(certificates.key),
            },
        },
    }
    (inet / "registry.yml").write_text(json.dumps(registry, indent=1), encoding="utf-8")
    # skopeo wants a signature policy; the sandbox's own test images are
    # unsigned.
    (inet / "policy.json").write_text(
        json.dumps({"default": [{"type": "insecureAcceptAnything"}]}), encoding="utf-8"
    )
    headscale = {
        "server_url": f"https://{HEADSCALE[0]}",
        "listen_addr": f"{HEADSCALE[1]}:443",
        "metrics_listen_addr": "127.0.0.1:9090",
        "grpc_listen_addr": "127.0.0.1:50443",
        "noise": {"private_key_path": str(inet / "noise_private.key")},
        "prefixes": {"v4": TAILNET[0], "v6": TAILNET[1], "allocation": "sequential"},
        "derp": {
            "server": {
                "enabled": True,
                "region_id": 999,
                "region_code": "sandbox",
                "region_name": "Orbyt sandbox",
                "stun_listen_addr": f"{HEADSCALE[1]}:3478",
                "private_key_path": str(inet / "derp_server_private.key"),
                "automatically_add_embedded_derp_region": True,
                "ipv4": HEADSCALE[1],
            },
            "urls": [],
            "paths": [],
            "auto_update_enabled": False,
        },
        "disable_check_updates": True,
        "database": {
            "type": "sqlite",
            "sqlite": {"path": str(inet / "headscale.sqlite")},
        },
        "tls_cert_path": str(certificates.certificate),
        "tls_key_path": str(certificates.key),
        "log": {"level": "warn"},
        "dns": {"magic_dns": False, "override_local_dns": False},
        "unix_socket": str(inet / "headscale.sock"),
        "unix_socket_permission": "0770",
    }
    (inet / "headscale.yaml").write_text(
        json.dumps(headscale, indent=1), encoding="utf-8"
    )
    # Pebble serves ACME on the HTTPS port; the ports it would validate
    # HTTP-01 and TLS-ALPN-01 on are the standard ones, which no test
    # uses.
    pebble = {
        "pebble": {
            "listenAddress": f"{ACME[1]}:443",
            "managementListenAddress": f"{ACME[1]}:{ACME_MANAGEMENT_PORT}",
            "certificate": str(certificates.certificate),
            "privateKey": str(certificates.key),
            "httpPort": 80,
            "tlsPort": 443,
            "ocspResponderURL": "",
            "externalAccountBindingRequired": False,
            "profiles": {
                "default": {
                    "description": "Orbyt's tests",
                    "validityPeriod": int(ACME_VALIDITY.total_seconds()),
                }
            },
        }
    }
    (inet / "pebble.json").write_text(json.dumps(pebble, indent=1), encoding="utf-8")
    return certificates
