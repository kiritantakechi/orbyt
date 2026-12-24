# Entry points of Orbyt. Every recipe runs the script of the same name in
# scripts/ (r4s-build-foundation D12). Run inside `nix develop`; build and test
# recipes need a Linux host and ORBYT_WORKDIR (see docs/dev-setup.md). A recipe
# passes its arguments on as "$@", each as given: an argument pasted into the
# command line would be read by the shell (release-integrity D8).

set shell := ["sh", "-eu", "-c"]
set positional-arguments

# List the available recipes
default:
    @just --list

# Print the pinned host tool versions (identical on the local VM and CI)
[group('build')]
env-report:
    scripts/env-report.sh

# Check out the pinned upstream sources (upstream.lock) into $ORBYT_WORKDIR/openwrt
[group('build')]
fetch:
    scripts/fetch.sh

# Apply patches/<repo>/*.patch on top of the pinned sources
[group('build')]
patch:
    scripts/patch.sh

# Compose a board's configuration, a profile's seeds (dev, ci) and the board's, and verify it
[group('build')]
config board profile="dev":
    scripts/config.sh "$@"

# Download every source the configured tree's build needs
[group('build')]
download:
    scripts/download.sh

# Print every board's id (boards/*.json), or check the named ones, as a JSON list
[group('build')]
boards *ids:
    scripts/boards.sh "$@"

# Check the board, fetch, patch, build the toolchain, then configure and build the board
[group('build')]
build board profile="dev": (boards board) fetch patch (toolchain-build profile) (config board profile)
    scripts/build.sh "$@"

# Check a built factory image against the base system, datapath and services specs
[group('image')]
image-audit image:
    scripts/image-audit.sh "$@"

# Run the system tests against the emulator, booting a board's built image
[group('test')]
test board profile="dev" *args:
    scripts/test.sh "$@"

# Print the names of the system tests' suites (tests/suites.toml), as a JSON list
[group('test')]
suites:
    scripts/suites.sh

# Run one suite of the system tests against a board's build, as CI does
[group('test')]
suite board profile name *args:
    scripts/suite.sh "$@"

# Run the unit tests that need no build (any Linux host)
[group('test')]
unit-test *args:
    scripts/unit-test.sh "$@"

# Open the host kernel's PPP to the test sandbox, after each VM restart (root)
[group('test')]
sandbox-prepare:
    scripts/sandbox-prepare.sh

# Check the packet marks of the configuration templates against config/marks.tsv (any host)
[group('quality')]
marks *dirs:
    scripts/marks.sh "$@"

# Run the code-standard checks, all or the named ones; changes nothing (any host)
[group('quality')]
check *names:
    scripts/check.sh "$@"

# Format with all formatters or the named ones (any host)
[group('quality')]
fmt *names:
    scripts/fmt.sh "$@"

# Create release keys (Linux or macOS): public halves into orbyt-keyring, --upload the private (maintainer)
[group('release')]
release-keys directory *args:
    scripts/release-keys.sh "$@"

# Sign one build's outputs for release with the pinned signing tools (no build tools)
[group('release')]
release-sign build signed *args:
    nix run .#sign-tools -- scripts/release-sign.sh "$@"

# Prepare a board's upgrade drill base: its latest stable release, or this build before one
[group('release')]
drill-base board:
    scripts/drill-base.sh "$@"

# Assemble the boards' signed builds into a release
[group('release')]
release-assemble signed release *args:
    scripts/release-assemble.sh "$@"

# Publish an assembled release on GitHub
[group('release')]
release-publish release:
    scripts/release-publish.sh "$@"

# Move upstream.lock to the upstream heads; the pull request's text to a file
[group('release')]
upstream-bump description *args:
    scripts/upstream-bump.sh "$@"

# Report the pins upstream.lock does not hold against upstream's newest (Markdown)
[group('release')]
pin-audit *args:
    scripts/pin-audit.sh "$@"

# Push an upstream bump's branch and open its pull request from upstream-bump's text (CI only)
[group('release')]
bump-open description:
    scripts/bump-open.sh "$@"

# Check the repository's GitHub settings the release pipeline relies on
[group('release')]
github-audit *args:
    scripts/github-audit.sh "$@"

# Create the private configuration repository and, if missing, the age key
[group('ops')]
config-init directory:
    scripts/config-init.sh "$@"

# Pin a router's SSH host key in the private configuration ($ORBYT_CONFIG_DIR)
[group('ops')]
config-trust host:
    scripts/config-trust.sh "$@"

# Push the private configuration ($ORBYT_CONFIG_DIR) to a router over SSH
[group('ops')]
config-push host *args:
    scripts/config-push.sh "$@"

# Prepare a GitHub-hosted runner (CI only)
[group('ci')]
runner-prepare:
    scripts/runner-prepare.sh

# Print the cache key of a profile's toolchain
[group('ci')]
toolchain-key profile="dev":
    scripts/toolchain-key.sh "$@"

# Print the emulator's cache key (CI only)
[group('ci')]
emulator-key:
    scripts/emulator-key.sh

# Build the emulator into a directory as a binary cache (CI only)
[group('ci')]
emulator-pack directory:
    scripts/emulator-pack.sh "$@"

# Import the emulator from emulator-pack's directory (CI only)
[group('ci')]
emulator-unpack directory:
    scripts/emulator-unpack.sh "$@"

# Print the download cache's key
[group('ci')]
download-key:
    scripts/download-key.sh

# Print the compiler cache key of a stage (host, or a board)
[group('ci')]
compiler-cache-key stage:
    scripts/compiler-cache-key.sh "$@"

# Say whether a cache of the paths fits next to the repository's caches (CI only)
[group('ci')]
cache-room +paths:
    scripts/cache-room.sh "$@"

# Decide the check main's rules require, from a run's results (CI only)
[group('ci')]
drill-check *results:
    scripts/drill-check.sh "$@"

# Cancel the older runs of this run's branch, but one that publishes (CI only)
[group('ci')]
runs-cancel:
    scripts/runs-cancel.sh

# Delete the caches a run superseded, and on the default branch merged branches' (CI only)
[group('ci')]
cache-prune toolchain:
    scripts/cache-prune.sh "$@"

# Build the host tools and the board-neutral cross toolchain
[group('ci')]
toolchain-build profile="dev":
    scripts/toolchain-build.sh "$@"

# Pack the host tools and cross toolchain into an archive
[group('ci')]
toolchain-pack archive:
    scripts/toolchain-pack.sh "$@"

# Restore the host tools and cross toolchain from an archive
[group('ci')]
toolchain-unpack archive:
    scripts/toolchain-unpack.sh "$@"

# Take a toolchain archive from the registry, when main's build published and attested it (CI only)
[group('ci')]
toolchain-pull key archive:
    scripts/toolchain-pull.sh "$@"

# Say whether the registry holds a toolchain archive (CI only)
[group('ci')]
toolchain-held key:
    scripts/toolchain-held.sh "$@"

# Publish a toolchain archive in the registry (main's CI only)
[group('ci')]
toolchain-push key archive:
    scripts/toolchain-push.sh "$@"

# Loop-mount the build volume in the Linux VM (root)
[group('workdir')]
workdir-mount *args:
    scripts/workdir-mount.sh "$@"

# Flush and unmount the build volume before unplugging the SSD (root)
[group('workdir')]
workdir-unmount *args:
    scripts/workdir-unmount.sh "$@"
