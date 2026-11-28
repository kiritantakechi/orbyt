# Design

## Context

- OpenWrt's ACME support is a wrapper, acme-common 1.5.3 (the packages feed), around a client: `/etc/config/acme` holds one `acme` section (the account's e-mail address, `debug`) and a `cert` section per certificate; `/etc/init.d/acme renew` starts one procd instance per enabled certificate, `/usr/lib/acme/hook get`, with the section's options and its `credentials` list in the instance's environment; a nightly cron line and a config trigger on `acme` both run `renew`. The client here is acme.sh 3.1.4 (acme-acmesh), whose DNS API scripts (acme-acmesh-dnsapi) include Cloudflare's, `dns_cf`. uacme, the feed's other client, has no DNS API scripts of its own.
- The hook issues with `acme.sh --issue --dns dns_cf` on the first run and `--renew` once the certificate's directory exists (`/etc/acme/<name>_ecc`), which acme.sh skips until the certificate is due. After either it links the certificate, key and chain into `/etc/ssl/acme/` under the main name (`link_certs`, each link only if nothing stands at its place) and calls `/usr/lib/acme/notify`, which runs the `acme` hotplug scripts and sends the ubus service event `acme.issue` or `acme.renew`.
- acme.sh sends each request with curl when there is one (the image has curl since dynamic-dns) and with wget otherwise, its headers as arguments: `-H "$_H1" ... -H "$_H5"`, `--header=` for wget. `dns_cf` sets `Authorization: Bearer <token>` among them, so the token is readable in `/proc/<pid>/cmdline` by every local process while a request to Cloudflare runs. acme.sh saves the token in its account configuration, `/etc/acme/account.conf`, which it makes 0600; `/etc/config/acme` is installed 0600.
- `dns_cf` finds the zone by asking for each suffix of the challenge's name (`zones?name=`), lists the TXT records of that name, creates one (`POST zones/<id>/dns_records`), and after the validation finds it by name and content and deletes it (`DELETE zones/<id>/dns_records/<id>`). Before it asks the CA to validate, acme.sh checks that the record is visible, over DNS-over-HTTPS at Cloudflare or Google, unless `dns_wait` (`--dnssleep`) tells it to wait that many seconds.
- uhttpd, with libustream-ssl in the image, listens for HTTPS when `listen_https` is set and its certificate and key exist; when they do not and it finds px5g or openssl, its init script generates a self-signed pair at the configured paths. The image has neither today and serves LuCI over HTTP alone; acme-acmesh brings openssl-util. The init script names the certificate and key as its instance's files and reloads on the `acme.renew` event, not on `acme.issue`.
- The package ships `/etc/config/acme` with an example e-mail address and two example certificates, disabled.
- The config push writes a uci configuration from `uci/<config>.uci.tmpl` in the private repository, `@path@` filled from the encrypted secrets, and reloads. The private repository holds the Cloudflare API token as `cloudflare.api_token` (dynamic-dns).
- The emulated internet serves its services over HTTPS with the sandbox's test CA, named by the ISP's resolver, a dnsmasq that answers its own records and refuses every other name. The Cloudflare stand-in (dynamic-dns D7) serves zones and their A and AAAA records from a store the tests write. The router trusts the test CA as a file beside its certificate bundle, which its Go programs read; curl reads the bundle alone, so dynamic DNS's tests name the CA in each service (`cacert`).
- Pebble 2.6.0, Let's Encrypt's ACME test server, is in the pinned nixpkgs. The sandbox's CA certifies its servers for thirty days.
- CI runs once, on the final head of a stack, as its release verification; a change is verified locally until then (2026-11-19).

## Goals / Non-Goals

**Goals:**
- A publicly trusted certificate for a name of the router, obtained and renewed without anything listening to the internet.
- LuCI over HTTPS with it on the LAN, from its issuance on.
- The API token readable by root alone and absent from every command line and the log.

**Non-Goals:**
- Challenges other than DNS-01, DNS providers other than Cloudflare, and CAs' own account features (external account binding). Other providers' scripts send their credentials however they build their requests; the headers' patch covers every one that sets them as acme.sh's own headers.
- Certificates for services other than the web interface, and for hosts on the LAN.
- A certificate re-issued when its names change: the wrapper renews an existing certificate's directory as it is; changing names means removing the certificate first, as upstream documents.
- Redirecting HTTP to HTTPS by default: the operator sets `redirect_https` once the certificate is there.

## Decisions

### D1. The packages

`config/services.seed` selects `acme-acmesh`, `acme-acmesh-dnsapi` and `luci-app-acme`; LuCI's language setting brings the page's Simplified Chinese strings. acme.sh over uacme: its DNS API scripts are the Cloudflare integration, where uacme would need one written. The wrapper's dependencies come with it: wget-ssl, openssl-util, socat.

### D2. No certificate until configured

`files/etc/uci-defaults/94-orbyt-acme` deletes the package's example certificates, `example_wildcard` and `example_subdomain`, while their first name is still the package's (`example.org`, `example.net`): on a fresh install, and on an upgrade that brings the package, where a certificate an operator configured under an example's name stays. The `acme` section stays with the package's placeholder address: the init script wants one before it reads the certificates, and with no certificate it registers no account.

### D3. The certificate in the skeleton, off

`scripts/config-init.d/uci/acme.uci.tmpl` sets the account's address and one certificate, `router`: `validation_method` `dns`, `dns` `dns_cf`, its `credentials` `CF_Token="@cloudflare.api_token@"`, its name a placeholder, `enabled` 0. The token is dynamic DNS's: one token that may edit the zone's DNS serves both. The certificate is the CA's default (an EC P-256 key, Let's Encrypt); the template names no server.

Alternative considered: a token of its own for certificates. Cloudflare's "Edit zone DNS" permission is what both need; a second secret would be the same token twice.

### D4. LuCI served with the certificate

The web server and the LAN's DNS are configured by the operator, in templates of their own that `docs/services.md` gives: `uhttpd.main.cert` and `key` at the wrapper's links (`/etc/ssl/acme/<name>.fullchain.crt`, `<name>.key`), and a `domain` record in `dhcp` that answers the certificate's name with the router's LAN address, so a LAN client reaches the router by the name the certificate holds. The skeleton holds neither: both name the certificate, which is the operator's.

What uhttpd does before the first certificate is there follows from premise 2.1 and 2.2: with openssl-util in the image, its init script may generate a self-signed pair where its configuration points. The image keeps upstream's behavior there (the stock configuration's own pair at `/etc/uhttpd.crt`), and the decisions below make a web server configured before the first issuance end on the issued certificate.

### D5. acme.sh's headers from a file (acme.sh patch)

acme.sh writes its request headers to a file in its temporary directory, made with umask 077, and has curl read them with `-H @<file>` (curl 7.55) and wget with a configuration file of `header =` lines (`--config`), in `_post` and `_get` alike, the file removed after the request. A patch in the packages feed's acme-acmesh (`patches/`), `Upstream-Status: Pending`, written up in `docs/patches.md`; it serves every DNS API script, as all set their credentials through `_H1` to `_H5`.

Alternatives considered:
- The headers on curl's standard input (`-H @-`): `_post` may send its body there.
- Leaving wget's path as it is, since the image's acme.sh uses curl: the patch is for the package, whose users may have wget alone; the wget path is tested with `ACME_USE_WGET` set through the certificate's `credentials`.

### D6. The links replace what stands in their place (wrapper patch, if premise 2.2 holds)

`link_certs` makes each link with `ln -sf`, where it skipped a link whose place was taken: a self-signed pair uhttpd generated at the configured paths before the first issuance, or a link left dangling, no longer keeps the issued certificate out. `patches/packages/`, `Upstream-Status: Pending`.

### D7. uhttpd reloads on an issued certificate (uhttpd patch, if premise 2.3 holds)

uhttpd's init script adds a trigger on `acme.issue` beside the one on `acme.renew`: a reload then restarts the instance, whose files the certificate and key are. `patches/openwrt/`, `Upstream-Status: Pending`.

### D8. An ACME CA and Cloudflare's DNS in the sandbox

- Pebble runs in the inet namespace as `acme.example.net`, its API's certificate the sandbox CA's, its nonce rejections off (`PEBBLE_WFE_NONCEREJECT=0`), validating over the ISP's resolver. The tests read its root from its management interface.
- The Cloudflare stand-in's API grows by what `dns_cf` uses: TXT records listed by name and content, created and deleted, and an empty answer for a name that is no zone. Its DNS, `orbyt_tests.sandbox.cloudflare_dns`, a daemon of the inet namespace, answers A, AAAA and TXT queries from the same store, and the ISP's resolver forwards the stand-in's zone to it: what the API wrote is what DNS shows, as at Cloudflare.
- The router trusts the test CA in its bundle: `trust_ca` appends it to `/etc/ssl/certs/ca-certificates.crt` besides the file it puts there, so curl and acme.sh trust the sandbox's servers as they trust any CA, and dynamic DNS's services lose their `cacert`.
- The tests' certificate is the skeleton's template filled in as an operator does, with the two options only the sandbox needs: `acme_server`, Pebble's directory, and `dns_wait`, since the sandbox has no public DNS-over-HTTPS resolver for acme.sh's own check (premise 2.5).

### D9. Tests and their evidence

`tests/services/test_certificates.py`, the services suite, on the module's router, online, with the test CA trusted:
- No certificate until configured: a fresh router's configuration holds no certificate; with the package's own file put back from `/rom` and the defaults run again it holds none either, and a certificate an operator made of an example is kept.
- Before the certificate is issued: with the web server configured for the certificate and the stand-in holding the requests, LuCI answers over HTTP.
- Issued once configured: the router holds the certificate, key and chain under the name; the stand-in's zone holds no TXT record; Pebble issued it.
- Served once issued: a LAN client resolves the name at the router, connects over HTTPS, verifies the chain against Pebble's root and the name, and gets LuCI's page (a TLS probe in `orbyt_tests.sandbox.netprobe`).
- A certificate due for renewal: with the router's clock past the certificate's renewal time (`days` set short, within the sandbox CA's thirty days), `/etc/init.d/acme renew`, the nightly cron line's command, yields a certificate with another serial, which the LAN client is served.
- A certificate not yet due: the same command asks Pebble and the stand-in for nothing.
- Readable by root alone: every file under `/etc` that holds the token is root's, 0600.
- No process's arguments: an issuance runs with the stand-in holding a response: no `/proc/*/cmdline` during the hold has the token, the held request carried it, and curl's recorded arguments name a file; once more with wget.
- Not in the logs: with `debug` 1, `logread` does not hold the token.
- The certificates' page: the administrator's menu holds the page under Services, and its ACL grants reading `/etc/config/acme`.

`tests/ops/test_config_push.py`'s "Secrets on the device" pushes the certificate's template too, filled in the same way: the token is on no sampled command line.

## Risks / Trade-offs

- [Let's Encrypt's rate limits on a misconfigured certificate] → The certificate is off until the operator names it; a failed issuance is retried at the nightly check only.
- [acme.sh's check of the record over public DNS-over-HTTPS is not what the sandbox runs] → Stated in D8; the path is acme.sh's own, unpatched.
- [A patch that upstream changes under it] → The patches are small and stated in `docs/patches.md`; the series stops at a patch that does not apply, named.
- [The router's clock set forward in a test] → Within the sandbox CA's validity; the module's router returns to its snapshot, which sets the clock.
- [The seed's packages move the toolchain key] → CI's host stage builds anew at the stack's release verification, once for the whole stack.
