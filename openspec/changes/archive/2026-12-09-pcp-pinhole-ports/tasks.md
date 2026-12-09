# Tasks

## 1. Image (design D1)

- [x] 1.1 Packages patch 0038: `100-pcpserver-no-pinhole-below-1024.patch` refuses a PCP pinhole below 1024 with `NOT_AUTHORIZED`; `PKG_RELEASE` 4.

  Verify: the series applies with `git am` on the pinned packages; the patched `pcpserver.c` of the release tarball compiles with the package's configure options, `-Wall -Wextra`, without a warning.

## 2. Documents and tests

- [x] 2.1 `docs/patches.md`: the write-up; `docs/services.md`, the port-mapping section.
- [x] 2.2 `tests/network/test_port_mapping.py`: a host asks by PCP for port 80 of its IPv6 address, is refused, and the internet does not reach the port.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the network suites pass in CI.
