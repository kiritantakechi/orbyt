# The ucode the `ucode` check compiles the device's ucode with (static-checks
# D3), and the unit tests run the router's half of config-push with: the commit
# OpenWrt's package/utils/ucode pins (openwrt-tools.json), as nixpkgs' of 2025-05
# refuses what the image's takes.
{ pkgs }:
let
  pin = (pkgs.lib.importJSON ./openwrt-tools.json).ucode;
in
pkgs.ucode.overrideAttrs (nixpkgs: {
  version = "0-unstable-${pin.version}";
  src = pkgs.fetchFromGitHub {
    owner = "ucode-lang";
    repo = "ucode";
    rev = pin.revision;
    inherit (pin) hash;
  };
  # nixpkgs' backports, which this commit already has.
  patches = [ ];
  # Its module uci, which the push reads the configuration with.
  buildInputs = nixpkgs.buildInputs ++ [
    pkgs.libubox
    pkgs.uci
  ];
})
