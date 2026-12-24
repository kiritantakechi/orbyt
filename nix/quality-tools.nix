# Orchestration and code standards (`just check`, `just fmt`), on every host.
{ pkgs, unstable }:
with pkgs;
[
  just
  git
  jq
  # the build workflow's path list, which scripts/lib/runs.sh reads
  yq-go
  # npm's registry, which the pin audit reads
  curl
  shellcheck
  shfmt
  nixfmt
  actionlint
  editorconfig-checker
  gitleaks
  # releases and the checks of the repository's GitHub settings
  gh
  # the host stage's toolchain in the registry (scripts/toolchain-pull.sh)
  oras
  # the release keys (scripts/release-keys.sh), on Linux and macOS
  openssl
  # the private configuration: secrets encrypted to an age key
  sops
  age
  unstable.uv
  # the LuCI apps' JavaScript, the workflows' security and the specs
  # (static-checks D2, D4, D5)
  eslint
  zizmor
  unstable.openspec
  # Orbyt's Rust daemons, at their minimum supported Rust
  # (crates/Cargo.toml; rust-daemons D6)
  rustc
  cargo
  clippy
  rustfmt
]
# nixpkgs builds no ucode for macOS, so its check runs on Linux alone, and so do
# the unit tests of config-push, for which uci comes with it.
++ lib.optionals stdenv.hostPlatform.isLinux [
  (import ./ucode.nix { inherit pkgs; })
  uci
]
