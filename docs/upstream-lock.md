# upstream.lock

`upstream.lock` pins the three upstream repositories the build uses: openwrt, packages and luci. Each line is one repository, with four whitespace-separated columns:

```
<name> <git-url> <commit-sha> <commit-epoch>
```

| Field | Meaning |
|---|---|
| `name` | `openwrt` is the main source tree; the others are feeds, and the name is both `feeds/<name>` and `patches/<name>/` |
| `git-url` | Where the source is fetched from (GitHub mirror) |
| `commit-sha` | The full 40-character commit SHA; the build checks out only this commit |
| `commit-epoch` | The commit time of this commit (Unix seconds); the value on the `openwrt` line is the build's `SOURCE_DATE_EPOCH` |

## How each part uses this file

- **`just fetch`**:
  - runs `git fetch --depth 1 origin <sha>` for each repository that does not have its commit yet, and checks that commit out in a new tree only: an existing tree stays where it is until `just patch` moves it;
  - writes every line of the generated `feeds.conf` in the form `src-git <name> <url>^<sha>`, plus one `src-link orbyt` line for the project's own feed.
- **`just patch`**:
  - makes, for every repository, the commit of its pinned commit with `patches/<name>/*.patch` applied in file-name order, in the object database and with a fixed committer identity and each patch's date, as `git am` would;
  - then moves the work tree to that commit in one checkout. Git writes only the files whose content differs from the commit the tree was on, so every other file keeps its modification time, and make rebuilds only what changed. A patch that does not apply stops the step, named, before any file changes, and one that applies in reverse is named as upstream's change already, to be dropped;
  - writes the openwrt `commit-epoch` to `version.date` in the source tree, which `scripts/get_source_date_epoch.sh` reads first.
  - As a result, the same lock and patches yield the same source tree SHA, no matter when or on which machine they are applied.

Why feeds are not fetched by `scripts/feeds update`: if a feed directory already exists and the config says `^sha`, upstream `scripts/feeds update` skips it without updating anything. So when a SHA in the lock changes, the local feed would not follow. That is why `fetch` checks out each feed itself, and `patch`, once the feeds are at their patched commits, only runs `feeds update -i` to rebuild the indexes before it installs the packages.

## Updating

`upstream.lock` itself is the record of what is pinned. It changes through the weekly bump (`.github/workflows/bump.yml`, `scripts/upstream-bump.sh`): every Monday the heads of the repositories' default branches are compared with the lock, and when any moved, a pull request from `bump/<date>` updates the SHA and commit time of each and lists the commits in between. It merges once its candidate has passed the upgrade drill (docs/release-flow.md). To bump by hand, run the same script and build before committing:

```sh
just upstream-bump /tmp/pull-request.md
```

## The other pins

The lock holds the three upstream repositories alone. Dependabot proposes the flake's inputs, the tests' Python packages, the crates of Orbyt's daemons (`crates/Cargo.lock`) and the actions (`.github/dependabot.yml`). The rest are pinned by hand:

- the sources the feed's packages fetch by tag (honk, einat, bpf-linker, doona, sing-box, the zsh plugins) or by commit (the sing-box dashboard and its colour schemes);
- the terminal's xterm.js and its fit addon, from npm (`orbyt-daemons`' Makefile);
- pnpm (doona's and the sing-box dashboard's Makefiles);
- OpenWrt's own tools that the host takes from Nix (`nix/openwrt-tools.json`): usign, ucert, fwtool and apk, which sign a release, and the ucode whose compiler checks the device's code.

`just pin-audit` reports them against upstream. It prints a Markdown table with ours, upstream's newest tag of the same form (a pre-release only for a pin that is one) and the newer tag's date; a pin to a commit, the dashboard's, is compared with the head of its default branch and that commit's date, and one from npm with the version its registry calls the latest. A pin that follows another is compared with that one, not with its newest release: doona and bpf-linker with what honk's pinned tag names in `.github/ci/pins.env` (they follow honk, `docs/supply-chain/honk.md`), the dashboard's colour schemes with the commit its submodule names at the dashboard's pin, each package's pnpm with the `packageManager` of its source's `package.json`, and each of OpenWrt's tools with the package of it at the lock's commit. The weekly bump runs it after the bump, with `--into` naming the pull request's text: the report is in the run's summary, and below that text when upstream moved. Moving a pin is a pull request of its own, with the review its supply-chain document asks for. OpenWrt's tools move with the lock instead, in the bump's own pull request: a stable release is signed by the apk that wrote its indexes (a candidate by main's, as all of signing is main's code), so the build fails while `nix/openwrt-tools.json` names another revision, archive or patch than the tree does (`tests/unit/test_shared_facts.py`).

```sh
just pin-audit
```
