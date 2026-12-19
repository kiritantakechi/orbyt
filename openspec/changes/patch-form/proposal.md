# Proposal

## Why

A review of every carried patch on 2026-12-18 (main 8479202) found no fault in what the patches do. It did find that their form departs from what their upstreams expect:

- **Package patches.** Of the 49 package patches that the series add, 22 are git format-patch output, with `diff --git` and `index` lines, and 27 are plain diffs, most without a `Date` header or the function names in their hunk headers. Neither is what OpenWrt's `make package/<name>/refresh` writes, and both forms occur for the same upstream (procd, libubox, netifd).
- **Subjects and messages.** 32 subjects of the OpenWrt series pass the 60 characters that OpenWrt's commit checks allow, and two message lines pass 75. Two series patches say something other than the package patch they add (busybox printf, logd).
- **Series files.** Some series patches were written by hand, without `index` lines or function names, beside the format-patch ones.
- **honk.** honk writes Conventional Commits (`fix(nfqueue): …`); the 11 patches for it do not.
- **Upstream's own fixes.** Three patches have an equivalent under review upstream that is not this project's (openwrt#27478, luci#9269 and #9200, pebble#585), and upstream took or superseded three others (packages 3a33dba, honk #483 and #585); the write-ups said none of it.
- **The name.** The patches and Orbyt's packages name their author by the handle `kiritantakechi`, where OpenWrt's packages and LuCI ask for a real name (LuCI: a first and a last) in From and Signed-off-by.
- **Smaller things.** procd.sh splits mount points with pathname expansion on, quotes one argument less than its neighbours and pipes one `ubus` answer to `jsonfilter` three times; autotools.mk lists the libtools twice; tailscale's makefile names `./files//`; a honk test calls `geteuid` without a `// SAFETY:` comment.

## What Changes

- Every package patch that a series adds is regenerated with quilt, as `make package/<name>/refresh` does, at the sources the series pins, under a git-am header (From, Date, Subject). Its content is the same.
- Every series patch is exported anew with git format-patch from the series commits, so that the series has one form; a subject past 60 characters is shortened, and the file is renamed with it, its number kept.
- honk's patches take Conventional Commits subjects.
- The write-ups name upstream's own fixes.
- The smaller things are fixed: `set -f` around the split, the quote, `jsonfilter -s`, `shift 2`, one `find`, one slash, the `// SAFETY:` comment.
- The patches (From, Signed-off-by, the notes in the kernel patches) and Orbyt's packages (`PKG_MAINTAINER`) name the maintainer Takechi Kiritan, at the same address.
- A new requirement of build/upstream-pinning, checked by tests/build/test_upstream_pinning.py, keeps the limits and the form.

## Capabilities

### Modified Capabilities

- `build/upstream-pinning`: patches in their upstream's form.

## Impact

patches/openwrt, patches/packages, patches/luci, patches/daeuniverse, patches/pebble, patches/qemu, feed/net/honk/patches, feed/net/einat/patches, docs/upstream, the makefiles of feed/, docs/patches.md, tests/orbyt_tests/model/patches.py, tests/build/test_upstream_pinning.py. The patched trees are the same but for procd.sh, autotools.mk, tailscale's makefile, the honk test and the name in the package patches' headers. The patches are in build.yml's paths: every push starts the full build.
