# cargo.mk: Cargo download caching and lockfile enforcement for feed Rust packages.
# Unlike upstream OpenWrt Rust packages that use pre-vendored source tarballs,
# feed packages fetch crates defined in Cargo.lock directly into DL_DIR/cargo
# with hash verification (--locked). Include after rust-package.mk or
# rust-host-build.mk and list in PKG_FILE_DEPENDS.

CARGO_HOME:=$(DL_DIR)/cargo
CARGO_PKG_ARGS:=--locked
CARGO_HOST_ARGS:=--locked
