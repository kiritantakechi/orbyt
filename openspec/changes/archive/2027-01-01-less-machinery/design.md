# Design

## Context

See `proposal.md` for motivation and scope. No release has been published, so the packages may change their files and interfaces freely. The format of a release stays as it is: the signed manifest already lists the SHA-256 of every file of a build, the packages among them.

## Goals / Non-Goals

**Goals:**
- Leave to `procd`, `curl`, and `tar` what they do well.
- Keep the state of a daemon in the kernel bound to its run, whichever way it ends.
- Take nothing from a release that its signature does not cover.

**Non-Goals:**
- Replacing `orbyt-proxy`'s own HTTP client. Its sockets carry the packet mark of the proxy's own traffic, which `curl` cannot set.
- Changes to how a page looks.

## Decisions

### D1. `procd` ends a daemon, the service's stop removes the rest

`orbyt_run` runs a daemon between a setup and a removal of kernel state, and hands on the signals. It no longer counts seconds: `procd` sends `SIGKILL` once `term_timeout` is over, to the jail and with it to the wrapper. The wrapper cannot remove anything then, and neither can a process that it left behind, because `procd` empties the instance's control group. `service_stopped` runs in the init script, outside that group and under the service's lock, so it waits for the group to be empty and removes the state again.

A daemon that crashes ends before its wrapper, which removes the state at once, as before.

Alternative considered: a helper process that outlives the wrapper needs a control group of its own and a rule for when it ends.

### D2. The manifest first

`orbyt-sync` downloads the manifest and its signature, verifies them, and checks the board, the channel, and the sequence. The upgrade image and the package archive follow only for a release that passes. `tar` gets the list of the packages from the manifest, so it writes those names alone, and `sha256sum` checks every one of them. An additional file, a second manifest, or a link in the archive is never written.

Refusing the whole release for an additional file, as before, needed a check of the archive's listing against patterns of allowed names. It protected nothing that the list does not.

### D3. `curl` downloads

`curl` is in the image for `acme.sh` and the dynamic DNS client. It follows redirects over HTTPS alone, gives up a transfer that stalls, and tries again. The client in `ucode` did the same in 200 lines, and with it goes the patch that the image carried for its module.

### D4. Both shades of a color together

`light-dark()` picks a shade by the element's `color-scheme`, which the page's `data-darkmode` attribute sets. Browsers have it since 2024. The values are the same as before.

### D5. The images of a declaration

`podman kube play --replace` removes the old Pod before it pulls the new one's images, so `orbyt-containers` pulls them first and has to read them from the declaration. `images.awk` strips an item's dash before it looks at the key, so a block scalar ends at the key's column and not at the dash's. A declaration in flow style is not read. Its images are pulled when podman plays it, after the old Pod is gone.

## Risks / Trade-offs

- A daemon that hangs is killed after `term_timeout`, not some seconds earlier. Until then a `sing-box` that hangs holds the LAN's traffic, as it did before the stop.
- `light-dark()` leaves the theme without colors in browsers older than May 2024.
