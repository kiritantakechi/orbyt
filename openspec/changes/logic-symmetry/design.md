# Design

## Context

See `proposal.md` for motivation and scope. Share links have no common standard: clients write TLS as `security=tls`, as `tls=1`, or leave it out where REALITY's settings are present, and most take the certificate's name from `host` when `sni` is missing. Both backends are rendered from the same parsed link.

## Goals / Non-Goals

**Goals:**
- Never dial a node with less protection than its link asks for.
- Give both backends the same reading of a link, so they differ only in what they support.
- Keep one implementation for each concept that several places share.

**Non-Goals:**
- Pinning certificates or ECH under `sing-box` where it has no equivalent. The node is left out with the reason.
- Switching the proxy's backend by a push.
- Other behavior changes in the code that is only restructured.

## Decisions

### D1. One reading of a link's security

`Stream` holds the security a link asks for, its server name, and its transport, and both backends take them from there. `security=` names it. Without that parameter REALITY's own settings (`pbk`, `sid`, `spx`) mean REALITY, and otherwise the `tls` flag decides. A flag that contradicts `security` or that is neither on nor off leaves the node out, because either guess may be the unprotected one. The parameters a backend cannot apply are checked after the protocol's own, for every protocol alike.

Alternative considered: dialing with `tls` on when in doubt would hide a broken link behind a handshake error in the backend's log.

### D2. The reason first, the node never silently

A node that is left out is named with its reason in the log and on the proxy's page, which already exists for unsupported transports. A pin or an ECH setting that `sing-box` cannot apply takes the same way.

### D3. The interval of a probe

RFC 6762 lets a record be multicast once per second, and once per 250 ms in answer to a probe. A host takes a name after three probes 250 ms apart, so the longer limit could leave all three unanswered. A query that carries records of its own is a probe.

### D4. No location is better than an old one

A writable layer that survives a move of the system to another disk still holds the previous disk's `/etc/fw_env.config`. Everything that reads the environment refuses without the file, so the hook removes it when it cannot write the new one.

### D5. The backend's selection stays on the router

`/etc/config/orbyt-proxy` holds which backend is selected. A push that writes it reloads no backend, and after the next boot the selected backend is disabled while the enabled one refuses to start. `orbyt-proxy use` does all the steps of a switch in order, so `config-push` refuses the template and names that command.

## Risks / Trade-offs

- A node with a pin, ECH, or contradictory TLS settings that was dialed without them until now disappears from its groups. The log and the page name it.
- A probe may now be answered four times a second. Only a query with records of its own gets that rate.
