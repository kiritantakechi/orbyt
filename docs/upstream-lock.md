# upstream.lock

`upstream.lock` pins the three upstream Git repositories consumed by the firmware build: `openwrt`, `packages`, and `luci`. Each line specifies one repository in four whitespace-separated columns:

```
<name> <git-url> <commit-sha> <commit-epoch>
```

| Field | Meaning |
|---|---|
| `name` | `openwrt` for the base build system; feed names (`packages`, `luci`) correspond to both `feeds/<name>` in the build tree and `patches/<name>/` in this repository |
| `git-url` | Upstream Git repository URL |
| `commit-sha` | Full 40-character commit SHA checked out by the build |
| `commit-epoch` | Commit timestamp in Unix seconds; the `openwrt` value defines the build's `SOURCE_DATE_EPOCH` |

## How build stages consume `upstream.lock`

- **`just fetch` (`scripts/fetch.sh`)**:
  - runs `git fetch --depth 1 origin <sha>` for any repository missing its locked commit, checking out fresh trees while leaving existing working trees untouched until `just patch` advances them;
  - generates `feeds.conf` with `src-git <name> <url>^<sha>` entries for upstream feeds plus `src-link orbyt` pointing at `feed/`.
- **`just patch` (`scripts/patch.sh`)**:
  - applies `patches/<name>/*.patch` in lexicographic filename order directly in each repository's Git object database on top of the locked commit, using a fixed committer identity, each patch's authored `Date`, and isolated Git configuration;
  - advances the working tree to the resulting commit in a single checkout so files whose contents did not change preserve their modification times and `make` rebuilds only affected targets. If any patch fails to apply, `just patch` aborts before modifying the working tree and names the failing patch (reporting explicitly when a patch applies in reverse because upstream already merged the change);
  - writes `openwrt`'s `commit-epoch` to `version.date` in the build tree, which `scripts/get_source_date_epoch.sh` reads first.
  - Because commit creation is independent of wall-clock time and host Git configuration, identical `upstream.lock` and `patches/` inputs produce identical patched tree SHAs across machines.

`just fetch` manages feed checkouts directly instead of running `scripts/feeds update` over the network: upstream `scripts/feeds update` skips existing feed directories pinned with `^<sha>` instead of advancing them when the lock SHA changes. Once `just patch` has checked out the patched feed commits, it runs `scripts/feeds update -i` solely to regenerate local package indexes before `scripts/feeds install`.

## Updating `upstream.lock`

`upstream.lock` is updated automatically by the weekly bump workflow (`.github/workflows/bump.yml`, `scripts/upstream-bump.sh`). Every Monday, the workflow compares each repository's upstream default-branch `HEAD` against `upstream.lock`; if any repository advanced, it pushes `bump/<date>` and opens a pull request listing the old and new SHAs and the commits in between. The pull request merges only after its signed release candidate passes the emulator upgrade drill on all boards ([release-flow.md](release-flow.md)).

To generate an upstream bump locally for testing before committing:

```sh
just upstream-bump /tmp/pull-request.md
```

## Auditing other pinned dependencies

While `upstream.lock` pins the three OpenWrt repositories and Dependabot (`.github/dependabot.yml`) proposes weekly updates for `flake.lock`, `tests/uv.lock`, `crates/Cargo.lock`, and GitHub Actions SHAs, several external dependencies are pinned directly in package Makefiles or JSON manifests:

- feed package upstreams pinned by tag (`honk`, `einat`, `bpf-linker`, `doona`, `sing-box`, `zsh-plugins`) or commit (`sing-box-dashboard` and its color-scheme submodule);
- `xterm.js` and `@xterm/addon-fit` from npm (`feed/utils/orbyt-daemons/Makefile`);
- `pnpm` tarballs (`feed/net/doona/Makefile` and `feed/net/sing-box-dashboard/Makefile`);
- host-side OpenWrt signing and verification tools (`nix/openwrt-tools.json`): `usign`, `ucert`, `fwtool`, `apk`, and `ucode`.

`just pin-audit` (`scripts/pin-audit.sh`) compares every manually pinned dependency against its authoritative upstream source and prints a Markdown status table:

- standalone release tags are compared against upstream's latest matching tag (considering pre-releases only when the current pin is a pre-release); commit pins against upstream's default-branch `HEAD`; npm pins against the npm registry's `latest` tag;
- coupled follower pins are compared against their leader rather than upstream `HEAD`: `doona` and `bpf-linker` against `.github/ci/pins.env` in `honk`'s pinned tag ([supply-chain/honk.md](supply-chain/honk.md)), `sing-box-dashboard` color schemes against the submodule commit recorded by the pinned dashboard revision, `pnpm` against each frontend's `packageManager` field in `package.json`, and `nix/openwrt-tools.json` against the corresponding package definitions in the locked `openwrt` tree.

`bump.yml` appends the `pin-audit` report to the workflow summary every week and includes it in bump pull request descriptions. Third-party feed pins are updated in dedicated pull requests accompanied by their supply-chain review checklist. By contrast, `nix/openwrt-tools.json` moves together with `upstream.lock` in bump pull requests so host signing tools always match the `openwrt` tree (`tests/unit/test_shared_facts.py` fails the check suite on any version, hash, or patch mismatch).

```sh
just pin-audit
```
