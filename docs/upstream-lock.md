# upstream.lock

`upstream.lock` pins the four upstream repositories the build uses: openwrt, packages, luci, and daeuniverse's OpenWrt feed (`daeuniverse`), which provides honk's LuCI pages. Each line is one repository, with five whitespace-separated columns:

```
<name> <git-url> <commit-sha> <commit-epoch> <bump>
```

| Field | Meaning |
|---|---|
| `name` | `openwrt` is the main source tree; the others are feeds, and the name is both `feeds/<name>` and `patches/<name>/` |
| `git-url` | Where the source is fetched from (GitHub mirror) |
| `commit-sha` | The full 40-character commit SHA; the build checks out only this commit |
| `commit-epoch` | The commit time of this commit (Unix seconds); the value on the `openwrt` line is the build's `SOURCE_DATE_EPOCH` |
| `bump` | How it moves: `weekly` with the weekly bump, or `reviewed`, only when the bump is run for it by name, after a review of its changes (release-chain-hardening D4) |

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

`upstream.lock` itself is the record of what is pinned. It changes through the weekly bump (`.github/workflows/bump.yml`, `scripts/upstream-bump.sh`): every Monday the heads of the `weekly` repositories' default branches are compared with the lock, and when any moved, a pull request from `bump/<date>` updates the SHA and commit time of each and lists the commits in between. It merges once its candidate has passed the upgrade drill (docs/release-flow.md). To bump by hand, run the same script and build before committing:

```sh
just upstream-bump /tmp/pull-request.md
```

A `reviewed` source, daeuniverse's feed, whose packages run as root beside honk and which no one else reviews, moves only by name. Read its commits since the pinned one first (`git log -p <sha>..origin/master` in its clone), as `docs/supply-chain/honk.md` does for honk's sources, then move it alone and commit the lock with the description it wrote:

```sh
just upstream-bump /tmp/pull-request.md --source daeuniverse
```

## The other pins

The lock holds the four upstream repositories alone. Dependabot proposes the flake's inputs, the tests' Python packages and the actions (`.github/dependabot.yml`). The rest are pinned by hand:

- the sources the feed's packages fetch by tag (honk, einat, bpf-linker, doona, sing-box, the zsh plugins) or by commit (the sing-box dashboard and its colour schemes);
- pnpm (doona's and the sing-box dashboard's Makefiles);
- Rust (`patches/packages/*-rust-update-to-*.patch`);
- the `reviewed` source.

`just pin-audit` reports them against upstream. It prints a Markdown table with ours, upstream's newest tag of the same form (a pre-release only for a pin that is one) and the newer tag's date; a pin to a commit, the dashboard's, is compared with the head of its default branch and that commit's date. A pin that follows another is compared with that one, not with its newest release: doona and bpf-linker with what honk's pinned tag names in `.github/ci/pins.env` (they follow honk, `docs/supply-chain/honk.md`), the dashboard's colour schemes with the commit its submodule names at the dashboard's pin, and each package's pnpm with the `packageManager` of its source's `package.json`. The weekly bump runs it after the bump, with `--into` naming the pull request's text: the report is in the run's summary, and below that text when upstream moved. Moving a pin is a pull request of its own, with the review its supply-chain document asks for.

```sh
just pin-audit
```
