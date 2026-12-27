# Release signing tools built directly from the pinned OpenWrt first-party
# sources rather than untrusted build-job outputs: apk-tools 3 signs and
# verifies package indexes; usign, ucert, and fwtool sign and verify firmware.
# `sign-tools --version` prints the four tool versions; `sign-tools <command>`
# runs a command (scripts/release-sign.sh) with those tools and minimal core
# utilities on PATH.
{ pkgs }:
let
  inherit (pkgs) lib stdenv;

  # Tool revisions pinned by OpenWrt's package Makefiles; tests/unit/test_shared_facts.py
  # verifies consistency with the tree, and pin-audit reports upstream drift.
  pins = lib.importJSON ./openwrt-tools.json;

  # project <name>: fetch an OpenWrt first-party repository at its pinned revision.
  project =
    name:
    pkgs.fetchgit {
      url = "https://git.openwrt.org/project/${name}.git";
      rev = pins.${name}.revision;
      inherit (pins.${name}) hash;
    };

  # Pinned OpenWrt commit from upstream.lock, used to fetch apk's upstream patches.
  openwrt = builtins.elemAt (builtins.match "(.*\n)?openwrt +[^ ]+ +([0-9a-f]{40}) .*" (lib.readFile ../upstream.lock)) 1;

  usign = stdenv.mkDerivation {
    pname = "usign";
    inherit (pins.usign) version;
    src = project "usign";
    nativeBuildInputs = [
      pkgs.cmake
      pkgs.pkg-config
    ];
    buildInputs = [ pkgs.libubox ];
    cmakeFlags = [ "-DUSE_LIBUBOX=ON" ];
  };

  ucert = stdenv.mkDerivation {
    pname = "ucert";
    inherit (pins.ucert) version;
    src = project "ucert";
    nativeBuildInputs = [
      pkgs.cmake
      pkgs.pkg-config
    ];
    buildInputs = [
      pkgs.libubox
      pkgs.json_c
    ];
    cmakeFlags = [ "-DUCERT_FULL=1" ];
    # ucert runs usign for every signature, from where OpenWrt installs it.
    postPatch = ''
      substituteInPlace usign-exec.c --replace-fail '"/usr/bin/usign"' '"${usign}/bin/usign"'
    '';
  };

  fwtool = stdenv.mkDerivation {
    pname = "fwtool";
    inherit (pins.fwtool) version;
    src = project "fwtool";
    nativeBuildInputs = [ pkgs.cmake ];
  };

  # Alpine's apk-tools, as the archive OpenWrt's source mirror packs of its
  # revision, whose hash is the tree's PKG_MIRROR_HASH (Alpine's own git refuses
  # automated clients such as CI runners), and with the tree's patches, so that
  # what signs an index is what writes it.
  apk = stdenv.mkDerivation {
    pname = "apk-tools";
    inherit (pins.apk) version;
    src = pkgs.fetchurl {
      url = "https://sources.openwrt.org/apk-${pins.apk.version}.tar.zst";
      inherit (pins.apk) hash;
    };
    patches = lib.mapAttrsToList (
      name: hash:
      pkgs.fetchurl {
        url = "https://raw.githubusercontent.com/openwrt/openwrt/${openwrt}/${pins.apk.directory}/patches/${name}";
        inherit hash;
      }
    ) pins.apk.patches;
    env.VERSION = pins.apk.version;
    nativeBuildInputs = [
      pkgs.meson
      pkgs.ninja
      pkgs.pkg-config
      pkgs.zstd
    ];
    buildInputs = [
      pkgs.openssl
      pkgs.zlib
    ];
    # As OpenWrt's host build (package/system/apk), without the built-in help.
    mesonFlags = [
      "-Dcrypto_backend=openssl"
      "-Durl_backend=wget"
      "-Dzstd=disabled"
      "-Dhelp=disabled"
      "-Ddocs=disabled"
      "-Dlua=disabled"
      "-Dpython=disabled"
      "-Dtests=disabled"
    ];
  };

  tools = [
    apk
    usign
    ucert
    fwtool
  ];

  sign-tools = pkgs.writeShellApplication {
    name = "sign-tools";
    runtimeInputs = tools ++ [
      pkgs.coreutils
      pkgs.findutils
      pkgs.gnused
      pkgs.jq
      # release-keys.sh makes the apk key with it
      pkgs.openssl
    ];
    text = ''
      if [ "''${1:-}" = --version ]; then
        ${lib.concatMapStrings (tool: ''
          echo "${tool.pname} ${tool.version}"
        '') tools}
        exit 0
      fi
      exec "$@"
    '';
  };
in
pkgs.symlinkJoin {
  name = "sign-tools";
  paths = [ sign-tools ] ++ tools;
  meta.mainProgram = "sign-tools";
}
