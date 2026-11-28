# Proposal

## Why

LuCI is served over plain HTTP: the administrator's password and session cross the LAN in the clear, and a browser has nothing to tell the router from whatever answers at its address. The maintainer's domains are at Cloudflare, so the router can hold a publicly trusted certificate for a name of its own without offering anything to the internet: the ACME DNS-01 challenge needs only the API token dynamic DNS already uses. The stock way to do that, acme.sh under OpenWrt's ACME wrapper, puts that token on command lines (curl's `Authorization` header for each request to Cloudflare), and the web server does not take a certificate up when it is first issued.

## What Changes

- **Certificates in the image**: acme.sh with OpenWrt's wrapper (acme-acmesh), its DNS API scripts (acme-acmesh-dnsapi) and LuCI's page (luci-app-acme). The image starts with no certificate configured and asks no CA for anything: the package's two example certificates go, on a fresh install and on an upgrade that brings the package.
- **A certificate by DNS-01 at Cloudflare, through the config push**: a certificate template in the private repository's skeleton, off until the operator names the certificate, with the API token of the secrets (`cloudflare.api_token`, the one dynamic DNS uses). Nothing listens to the internet for it. The router renews it nightly once it is due.
- **LuCI over HTTPS with it**: with the web server configured for the certificate and the router's name answered on the LAN (two templates the documentation gives), a LAN client reaches LuCI over HTTPS by that name, the certificate verified, as soon as it is issued and after each renewal, without a restart by hand.
- **The token off every command line** (a patch to acme.sh in the packages feed, meant for upstream): acme.sh hands curl its request headers in a file only root reads, so the token is in no process's arguments; the files that hold it on the router are root's alone.
- **The web server takes a first certificate up** (two patches meant for upstream, their premises seen on the emulator): uhttpd reloads when a certificate is issued, not only when one is renewed, and the wrapper's links to a certificate replace whatever stands in their place, so a web server configured before the first issuance ends on the issued certificate. With openssl in the image, uhttpd answers over HTTPS from the first boot with a certificate it signed itself, as stock OpenWrt does; HTTP stays.
- **An ACME CA and Cloudflare's DNS in the test sandbox**: Pebble, Let's Encrypt's test server, on the emulated internet, and the Cloudflare stand-in grown by the records' creation and removal and by a DNS server that answers from the same records, which Pebble validates against. The router trusts the sandbox's CA in its certificate bundle, as an added CA is trusted, and dynamic DNS's tests no longer name the CA themselves.

## Capabilities

### New Capabilities
- `services/certificates`: the router's certificate from an ACME CA: its issuance by DNS-01 at Cloudflare and its renewal, the web interface served with it, the secrecy of the API token, the image starting with none, and the certificates in the web interface.

### Modified Capabilities
- `ops/config-push`: "Secrets stored encrypted" adds a certificate to the push whose secrets stay off command lines: the Cloudflare API token while the certificate is issued.

## Impact

- `config/services.seed`: acme-acmesh, acme-acmesh-dnsapi, luci-app-acme (its Simplified Chinese strings follow LuCI's language setting); they bring wget-ssl, which becomes the image's `wget`, openssl-util and socat.
- `patches/packages/`: acme.sh's request headers from a file, and the wrapper's links; `patches/openwrt/`: uhttpd's reload on an issued certificate; each written up in `docs/patches.md`. The register of reviewed warnings for what the new packages bring (`tests/reviewed-warnings.toml`).
- `files/etc/uci-defaults/94-orbyt-acme`: the package's example certificates removed while they are the package's.
- `scripts/config-init.d/uci/acme.uci.tmpl`: the certificate, off.
- `flake.nix`: Pebble among the sandbox's servers.
- Tests: `tests/services/test_certificates.py` against Pebble (`acme.example.net`) and the Cloudflare stand-in, its API grown by TXT records and its DNS (`tests/orbyt_tests/sandbox/cloudflare_dns.py`); a TLS probe for the LAN client (`orbyt_tests.sandbox.netprobe`); the router's trust in the test CA moved into its bundle (`orbyt_tests.device.trust`); the config push's secrets test extended to the certificate.
- `docs/services.md` (certificates, LuCI over HTTPS) and `docs/ops.md` (the template).
- CI: the seed's new packages move the host-toolchain key again, within the stack's one release verification; the change itself is verified locally.
