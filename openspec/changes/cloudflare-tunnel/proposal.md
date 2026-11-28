# Proposal

## Why

The router's services are for the LAN alone, and reaching one from outside takes a VPN client on the device that asks. A Cloudflare Tunnel publishes a chosen service under a name of the maintainer's zone without opening a port: the router's connector, cloudflared, dials Cloudflare's edge outward, and Cloudflare's dashboard says which hostname goes to which local service and who may ask (Access). The stock package starts the connector with the tunnel's token on its command line, where every local process reads it, and writes a log file in memory that nothing ever shortens.

## What Changes

- **The connector in the image**: cloudflared and LuCI's page for it (luci-app-cloudflared). The image starts with no tunnel: the connector does not run and nothing asks Cloudflare for anything until a token is configured and the tunnel enabled.
- **A remotely managed tunnel, through the config push**: a new secret, `cloudflare.tunnel_token`, and a template in the private repository's skeleton with the tunnel off until the operator has made it in the dashboard. Once on, the connector dials Cloudflare's edge from the WAN, and again after each redial; the router opens nothing to the internet for it.
- **The token off the command line** (a patch to the package's init script, meant for upstream): the connector takes the token from its environment, which only root reads, and a changed token restarts it.
- **The connector started again for as long as the tunnel is on** (a patch to the init script, its premise seen on the emulator): cloudflared ends when it cannot resolve Cloudflare's edge, and the package lets procd give it up after six such ends, three and a half minutes into an outage; the tunnel then stays down after the outage is over. The connector is respawned without a limit.
- **The connector's log in the system log alone** (premise to be seen on the emulator first): the package's default log file is appended to for as long as the router runs and is read whole by LuCI's log page, which stops showing it once it outgrows what rpcd reads. The image's connector logs to the system log, as its other services do, and LuCI's page reads it from there. LuCI's page of an account's tunnels, which cannot list a tunnel run on a token, says so in place of an error dialog over a view that never loads.
- **Cloudflare's edge in the test sandbox, as far as a dial**: the emulated internet names the edge the way Cloudflare's DNS does and records who dials it. What a tunnel then carries is between cloudflared and Cloudflare's own edge, whose protocol no stand-in here speaks: the tests show the connector configured, started, dialing and kept secret, and the tunnel itself is seen with the maintainer's account.

## Capabilities

### New Capabilities
- `services/cloudflare-tunnel`: the router's connector to a Cloudflare Tunnel: its dial out once configured and after a redial, its restart through an outage, the image starting with none, the secrecy of the tunnel's token, a changed configuration taking effect, its log, and the tunnel in the web interface.

### Modified Capabilities
- `ops/config-push`: "Secrets stored encrypted" adds the tunnel's token to the secrets, and the tunnel to the push whose secrets stay off command lines.

## Impact

- `config/services.seed`: cloudflared, luci-app-cloudflared (its Simplified Chinese strings follow LuCI's language setting); a Go program of some tens of megabytes in the image.
- `patches/packages/`: the init script's token in the environment and its respawn without a limit, and the default configuration without a log file; `patches/luci/`: the log page reading the system log, and the tunnels page rendering a listing that failed; each written up in `docs/patches.md`. The register of reviewed warnings for what the new packages bring (`tests/reviewed-warnings.toml`).
- `scripts/config-init.d`: the secret `cloudflare.tunnel_token` and `uci/cloudflared.uci.tmpl`, the tunnel off.
- Tests: `tests/services/test_cloudflare_tunnel.py` against a stand-in for the edge's addresses (`tests/orbyt_tests/sandbox/cloudflare_edge.py`) named by the ISP's resolver; the config push's secrets test extended to the tunnel's token.
- `docs/services.md` (making the tunnel, its hostnames and Access, what the router runs) and `docs/ops.md` (the secret and the template).
- CI: the seed's new packages move the host-toolchain key again, within the stack's one release verification; the change itself is verified locally.
