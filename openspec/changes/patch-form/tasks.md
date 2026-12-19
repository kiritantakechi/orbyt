# Tasks

## 1. Package patches in refresh form (design D1)

- [x] 1.1 Regenerate the 49 package patches the series add with quilt at the pinned sources, under a git-am header.
- [x] 1.2 Check the form in tests/build/test_upstream_pinning.py.

  Verify: `just unit-test tests/build/test_upstream_pinning.py`; `just patch` on a fresh tree gives the same trees as the series commits they were made from.

## 2. One form for the series (design D2, D3, D4)

- [x] 2.1 Shorten the subjects past 60 characters and rewrap the two long message lines; rename the files, numbers kept, and their write-ups' names.
- [x] 2.2 Export every series patch with git format-patch from its series commit.
- [x] 2.3 honk's patches with Conventional Commits subjects and the `// SAFETY:` comment.
- [x] 2.4 procd.sh: `set -f` around the split of mount points, `"$1"`, `jsonfilter -s`, `shift 2`; autotools.mk's single `find`; tailscale's slash.
- [x] 2.5 The write-ups name upstream's own fixes.
- [x] 2.6 Name the maintainer Takechi Kiritan in the patches' From and Signed-off-by, the kernel patches' notes and the feed's `PKG_MAINTAINER`; export the series anew.

  Verify: `just check`; `just unit-test`.

## 3. Verification

- [x] 3.1 CI on the branch: the build, every suite on both boards, and the run's row in docs/ci.md.

  Verify: the pull request's build and check runs pass.
