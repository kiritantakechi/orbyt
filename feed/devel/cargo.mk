# cargo.mk: how this feed's Rust packages fetch their crates (upstream-rust D3).
# OpenWrt's Rust packages build offline, from a tarball of their vendored crates
# on its source mirror, where this feed's are not. Here cargo fetches the crates
# itself, as Cargo.lock pins them, each with its hash, and keeps them with the
# other downloads, so that a rebuild fetches none again. A package includes this
# after rust-package.mk or rust-host-build.mk; its PKG_FILE_DEPENDS names this
# file.

CARGO_HOME:=$(DL_DIR)/cargo
CARGO_PKG_ARGS:=--locked
CARGO_HOST_ARGS:=--locked
