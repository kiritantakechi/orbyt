# network/proxy-engine Specification

## Purpose
Define `orbyt-proxy`, the backend-agnostic proxy control plane that merges user TOML configuration, fetches and caches remote node subscriptions directly over WAN, resolves outbound group membership and multi-hop dial chains, omits and logs unsupported nodes, and atomically validates and renders configuration for the selected backend (`sing-box` or `honk`).

## Requirements

### Requirement: One model for the proxy
The proxy SHALL be configured through backend-neutral TOML files in `/etc/orbyt-proxy`, merged in lexical filename order key-by-key across tables and by name across named entries. `orbyt-proxy` SHALL reject duplicate scalar assignments, missing required fields, unknown keys (including firmware-owned settings), and values invalid for either backend—reporting the offending file, key, or entry—while any valid model SHALL start both `sing-box` and `honk`.

#### Scenario: A model in two files
- **WHEN** routing rules live in one TOML file under `/etc/orbyt-proxy` and outbound nodes plus API token live in a second file
- **THEN** `orbyt-proxy` renders identical backend output as a single combined file, and rejects a third file redefining an already-set key while naming that file and key

#### Scenario: An entry in two files
- **WHEN** one file defines an outbound group's node filter, a second file adds detour chaining to that same group, and a file declares a subscription lacking a `url`
- **THEN** `orbyt-proxy` merges the split group cleanly while rejecting the incomplete subscription by name and missing key

#### Scenario: A key the model does not know
- **WHEN** a model file attempts to set backend-specific `lan_interface`
- **THEN** `orbyt-proxy` rejects the model naming the file and unknown key and leaves existing backend configuration untouched

#### Scenario: A value that one backend refuses
- **WHEN** a model contains a CIDR prefix length with a leading zero, a regex dialect unsupported by one backend, or duplicate group members
- **THEN** `orbyt-proxy` rejects the model naming the key and invalid value regardless of which backend is currently selected

#### Scenario: A model at the edges of what it may say
- **WHEN** a model configures hourly URL tests, a hostname-based direct DNS server, and an empty auto-test group falling back to `direct`, and starts the backend
- **THEN** the backend initializes its datapath, routes proxied traffic via configured nodes, and sends traffic matching the empty group direct

### Requirement: The firmware's model
Firmware SHALL ship a built-in fallback model outside `/etc/orbyt-proxy` that `orbyt-proxy` uses strictly when `/etc/orbyt-proxy` contains zero model files (never merging the two). Firmware images SHALL ship `/etc/orbyt-proxy` empty so upgrades preserve user model files intact regardless of their filenames.

#### Scenario: A router without a model
- **WHEN** `/etc/orbyt-proxy` contains no model files (as on a fresh install) and `orbyt-proxy` renders configuration
- **THEN** it renders the built-in direct-only firmware fallback model containing zero external proxy nodes

### Requirement: Subscriptions fetched direct
`orbyt-proxy` SHALL fetch subscription URLs directly—verifying HTTPS peers against the system CA bundle, binding sockets with the router's proxy-bypass packet mark, and resolving hostnames via the model's bootstrap DNS (or WAN DNS if unset)—so fetches bypass proxy routing rules and work without a running backend. Subscriptions SHALL supply newline-delimited share links in raw text or Base64 encoding.

#### Scenario: A subscription at a proxied address
- **WHEN** routing rules direct a subscription server's IP through the proxy and `orbyt-proxy` runs a subscription update
- **THEN** the fetch egresses directly from the router's WAN IP and renders the fetched node into the active backend configuration

### Requirement: Subscriptions fetched when due
`cron` SHALL invoke `orbyt-proxy` updates hourly, and `netifd` SHALL invoke one each time the WAN comes up, so a router configured without a WAN gets its nodes as soon as it has one. Each update run SHALL re-fetch a subscription only once its configured refresh interval (defaulting to 24 hours) has elapsed since its last successful fetch, re-render the active backend configuration from cached subscriptions, and trigger a backend service reload even when rendered output is unchanged.

#### Scenario: An update within the interval
- **WHEN** `orbyt-proxy` runs two scheduled updates inside a subscription's refresh interval
- **THEN** the remote URL is fetched only once, and `root`'s crontab schedules hourly update runs

#### Scenario: An update after a reload that did not come
- **WHEN** a new backend configuration was previously written without notifying the running backend process and `orbyt-proxy` runs an update
- **THEN** the update reloads the backend service onto the newly rendered configuration

#### Scenario: The WAN comes up
- **WHEN** a subscription has not been fetched yet and the router's WAN session is established anew
- **THEN** `orbyt-proxy` fetches the subscription without waiting for the hourly run, and proxied traffic egresses through the fetched node

### Requirement: A fetch ends within a minute
Every subscription fetch—including DNS resolution and HTTP redirects—SHALL enforce an end-to-end 60-second deadline regardless of slow resolvers or trickling servers, accepting delayed responses arriving before timeout, retrying truncated UDP DNS answers over TCP, and attempting both IPv4 and IPv6 endpoints sequentially.

#### Scenario: An answer that takes its time
- **WHEN** a DNS resolver answers an initial query packet after a retry is sent, or a socket wait is interrupted by a signal
- **THEN** `orbyt-proxy` accepts the valid DNS response within the deadline

#### Scenario: A server that never ends its answer
- **WHEN** an HTTP subscription server drips body bytes indefinitely without closing
- **THEN** the fetch aborts with a timeout error once the 60-second deadline expires

#### Scenario: A redirect that names a page of its own
- **WHEN** a subscription server returns an HTTP redirect whose `Location` header is a relative path (with URL-like query parameters) or a bare query string (`?...`)
- **THEN** `orbyt-proxy` resolves the relative target against the origin URL and follows the redirect on the same host

### Requirement: A failed fetch keeps the last good copy
`orbyt-proxy` SHALL cache each subscription's last known-good share-link list in a root-only (`0600`) file updated solely when content changes. Any fetch failing at transport/HTTP level, truncating mid-body, or yielding zero share links SHALL retain the cached file, log the failure naming the subscription, exit nonzero, and keep cached nodes active. Cache files for removed subscriptions SHALL be deleted on the next fetch run.

#### Scenario: A subscription gone
- **WHEN** a previously cached subscription URL returns HTTP `404` during a forced refresh
- **THEN** the fetch exits nonzero logging the `404` status and retained cache, keeps the `0600` cached copy, and preserves outbound traffic through the cached node across subsequent updates

#### Scenario: An answer that is no list
- **WHEN** a subscription endpoint returns plain prose text containing an informational URL rather than proxy share links
- **THEN** the parser extracts zero valid share links and treats the fetch as failed

#### Scenario: An answer that ends early
- **WHEN** the server closes the connection prematurely before satisfying `Content-Length`, chunked EOF, or TLS `close_notify`
- **THEN** `orbyt-proxy` rejects the truncated payload as a failed fetch

### Requirement: Groups select their nodes by name
`orbyt-proxy` SHALL resolve group members deterministically: filters scan selected sources (inline nodes or subscriptions, defaulting to all), matching inclusion regexes minus exclusion regexes. Inline nodes precede subscriptions in model order, deduplicating identical links, naming nodes from URI fragments (adding numeric suffixes on collisions), matching order across backends, and substituting a group's fallback when empty.

#### Scenario: A group of one region's nodes
- **WHEN** one group filters two subscriptions for regional names while excluding expired tags, and a second group combines a named inline node with case-insensitive subscription matches
- **THEN** the first group contains strictly non-expired regional nodes and the second orders the inline node ahead of matching subscription nodes

#### Scenario: A group left with no node
- **WHEN** a group's regex matches zero nodes alongside a populated catch-all group
- **THEN** both backends render the empty group wired cleanly to its declared fallback target

### Requirement: Nodes dialed through a group
A group MAY specify a transit (`detour`/`way`) group so backends dial each member through that transit group's chosen node (exposing the final node's IP to targets), keeping separate copies per transit path. Transit groups MAY chain recursively, but `orbyt-proxy` SHALL reject models with group cycles (across members, fallbacks, or transit links), chains over 4 hops, or group nesting deeper than 8 levels.

#### Scenario: A node behind another
- **WHEN** traffic routes to an exit group whose node accepts connections exclusively from a relay IP, configured with that relay's group as its transit hop
- **THEN** traffic chains through the relay to the exit node and targets observe the exit node's external IP

#### Scenario: Every node of a list on the way
- **WHEN** a group containing every supported protocol share link in the test corpus is chained behind a single-node transit group
- **THEN** the generated configuration passes native backend validation

#### Scenario: A node in groups of different ways
- **WHEN** two groups dial a shared node via transit group A while a third group dials that same node via transit group B
- **THEN** the rendered config emits distinct transit-bound node instances alongside any direct instance so each group dials through its own transit path

#### Scenario: A chain that no backend follows
- **WHEN** group transit links form a loop or exceed the 4-hop chain or 8-level group-nesting limits
- **THEN** `orbyt-proxy` rejects the model and names the offending group or cycle

### Requirement: Nodes keep the protection their links ask for
`orbyt-proxy` SHALL render a node with TLS or REALITY whenever its link asks for it, by `security`, by a `tls` flag, or by REALITY's settings alone, and SHALL have the certificate checked for the link's `sni`, else for its `host`. It MUST leave out, with the reason, a node whose TLS settings contradict each other or cannot be read, and one with a certificate pin or ECH that the selected backend cannot apply.

#### Scenario: TLS asked for in another way
- **WHEN** one link asks for TLS by `tls=1`, one for REALITY by its public key alone, and one names its server by `host` alone
- **THEN** both backends dial the first over TLS, the second over REALITY, and check the third's certificate for that host

#### Scenario: A protection that cannot be applied
- **WHEN** links pin a certificate, set ECH, or set `tls=0` beside `security=tls`
- **THEN** each backend that cannot apply the setting leaves the node out and names the setting

### Requirement: Nodes the backend cannot dial left out, named
Whenever a share link uses a URI scheme, transport, or parameter combination unsupported by the active backend, `orbyt-proxy` SHALL omit solely that node from the rendered backend config and log its name and omission reason on every render so a single incompatible node never breaks remaining nodes. Equivalent parameter spellings across link formats SHALL be normalized, and nodes indistinguishable to the backend SHALL be deduplicated into one entry.

#### Scenario: A subscription with a node the backend does not dial
- **WHEN** a subscription contains an unsupported protocol link alongside a supported node link
- **THEN** `orbyt-proxy` logs the omitted node with its reason, excludes it from rendered output, and dials the supported node normally

#### Scenario: Each part of a link
- **WHEN** share links exercising supported, aliased, missing, and invalid link parameters are rendered against both backends
- **THEN** each link is either normalized into a valid dialable node or omitted with an exact field-level diagnostic

#### Scenario: Every node of a list at once
- **WHEN** a model includes every test-corpus share link supported by a given backend and renders for that backend
- **THEN** the backend's native configuration validator passes the rendered output

#### Scenario: A server under two names
- **WHEN** a subscription prepends an informational quota-notice entry reusing the exact server/credential endpoint of a real node below it
- **THEN** `honk`'s rendered configuration deduplicates the endpoint once and maps groups referencing either entry onto it

### Requirement: Nodes that cannot be behind another left out
If the selected backend cannot dial a particular node over a group's configured transit hop (for example, protocols `honk` supports only direct from the router, or QUIC nodes chained behind a TCP-only hop), `orbyt-proxy` SHALL omit that node from the chained group—MUST NOT silently dial it direct—and SHALL log the node, transit group, and reason on every render.

#### Scenario: A node that goes behind no other
- **WHEN** a transit-chained group selects nodes whose transport `honk` supports only direct plus QUIC nodes chained behind a UDP-less relay
- **THEN** `honk` omits those nodes from the chained group while logging each node, transit group, and reason, whereas `sing-box` retains the supported chains

### Requirement: The backend's configuration rendered from the model
`orbyt-proxy` SHALL render the selected backend's config from the TOML model and cached subscriptions, writing to disk strictly when content changed and only after passing the backend binary's native config check (invoked identically to the init service). Service start and reload hooks SHALL render first; if rendering or validation fails, `orbyt-proxy` SHALL log the error and preserve the last valid config on disk so the backend continues running it.

#### Scenario: A model that does not render
- **WHEN** `/etc/orbyt-proxy` is edited on disk to reference an undeclared outbound group and the backend service restarts
- **THEN** `orbyt-proxy` logs the render error, retains the previous valid backend config, and keeps proxied traffic flowing

### Requirement: One backend at a time
Exactly one proxy backend (`sing-box` by default, or `honk`) SHALL be selected and permitted to run at any time; the unselected backend MUST refuse to start and log why. Switching backends SHALL first render and validate the model for the target backend—aborting untouched on error—before updating selection, stopping and disabling the old backend, and starting/enabling the new backend matching prior active/boot-enabled state (healing any interrupted dual-enabled state).

#### Scenario: Switch the backend
- **WHEN** the running proxy switches from `sing-box` to `honk` and subsequently switches back
- **THEN** `honk` becomes selected, `sing-box` stops, disables, and detaches its datapath, `honk` enables and takes over proxied traffic while `sing-box` refuses manual start, and switching back cleanly restores `sing-box`

#### Scenario: Switch to a backend the model does not render for
- **WHEN** the on-disk model contains an invalid group reference and a backend switch is requested
- **THEN** the switch exits nonzero reporting the render error while leaving backend selection, the running backend process, and the disabled alternate backend untouched

#### Scenario: A proxy that is not both on and enabled
- **WHEN** a backend switch runs while the proxy is running without boot-enable, boot-enabled while stopped, or left dual-enabled by an interrupted switch
- **THEN** the outgoing backend is stopped and disabled while the incoming backend starts only if one was running and enables at boot only if one was enabled

#### Scenario: Switch to the selected backend
- **WHEN** the already-selected backend is running while the alternate backend remains erroneously enabled at boot, and a switch to the already-selected backend runs
- **THEN** the alternate backend is disabled at boot while the active backend process continues running uninterrupted and enabled

### Requirement: The proxy in the web interface
`luci-app-orbyt-proxy` SHALL provide a unified web page across backends showing active selection, per-backend service status, subscriptions (node counts and last-fetch timestamps), omitted nodes per backend, non-secret API/UI bind metadata (redacting subscription URLs, share links, and API tokens), and separate engine versus backend logs. Administrators SHALL be able to start, stop, restart, toggle boot startup, force subscription refreshes, and switch backends.

#### Scenario: The proxy's state
- **WHEN** the LuCI proxy page loads while the proxy is running with a fetched subscription and active native API
- **THEN** it displays the active backend running/enabled with datapath attached, the alternate backend installed/stopped, subscription node names and fetch time, omitted nodes per backend, and API listen/host/UI path while redacting subscription URLs, share links, and tokens

#### Scenario: Update from the page
- **WHEN** an administrator triggers a manual subscription update from LuCI inside the normal refresh interval
- **THEN** `orbyt-proxy` forces a fresh fetch, routes traffic via the updated node, and displays engine update logs separately from backend daemon logs

#### Scenario: Switch from the page
- **WHEN** LuCI requests a switch first to an uninstalled backend name, then to the installed alternate backend, followed by a switch back
- **THEN** the invalid backend switch is rejected untouched, the valid switch activates and enables the alternate backend while disabling the first, and switching back restores the original backend

#### Scenario: The proxy's service from the page
- **WHEN** an administrator restarts, stops, starts, and toggles boot-enable for the proxy from LuCI
- **THEN** restart spawns a new backend PID, stop tears down both process and datapath, start restores proxying, and the boot-enable flag tracks the toggle

### Requirement: One run of the engine at a time
`orbyt-proxy` subscription updates and backend switches SHALL serialize on an exclusive lock so concurrent invocations queue cleanly while still permitting backend service start/reload hooks to proceed. Whenever an engine lock is held or a backend service transition is in flight, LuCI SHALL display a busy state and reject start, stop, restart, update, and switch actions with an explanation while keeping the boot-enable toggle operable.

#### Scenario: An operation while another runs
- **WHEN** a queued engine update waits on another run's lock while LuCI requests start, stop, restart, update, and switch operations
- **THEN** LuCI reports the proxy busy and rejects each mutating action until the lock releases, the queued update completes, and busy state clears

#### Scenario: A reload while an update runs
- **WHEN** the model changes and the backend service reloads concurrently while an engine update is running backend config validation
- **THEN** both operations complete cleanly without corrupting output files, leaving the backend running the latest valid configuration and forwarding proxied traffic
