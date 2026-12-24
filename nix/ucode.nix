# The ucode the `ucode` check compiles the device's ucode with (static-checks
# D3), and the unit tests run the router's half of config-push with: the commit
# OpenWrt's package/utils/ucode pins (2026-12-13), as nixpkgs' of 2025-05 refuses
# what the image's takes.
{ pkgs }:
pkgs.ucode.overrideAttrs (nixpkgs: {
  version = "0-unstable-2026-12-13";
  src = pkgs.fetchFromGitHub {
    owner = "ucode-lang";
    repo = "ucode";
    rev = "fda347dd78e9e5be0bc52ec64ee8b99103ee4cbe";
    hash = "sha256-8cHwhVO5I0QOkOYFXcAJZTCr+Bpzwg8Vhsr423vaI/g=";
  };
  # nixpkgs' backports, which this commit already has.
  patches = [ ];
  # Its module uci, which the push reads the configuration with.
  buildInputs = nixpkgs.buildInputs ++ [
    pkgs.libubox
    pkgs.uci
  ];
})
