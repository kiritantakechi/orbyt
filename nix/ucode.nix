# Host ucode pinned to the exact revision OpenWrt's package/utils/ucode builds
# (openwrt-tools.json), used by the `ucode` static check and by host-side
# config-push unit tests.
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
