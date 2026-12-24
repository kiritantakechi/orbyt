# The release signing tools (r4s-release-pipeline D2), built here from the
# first-party sources the pinned OpenWrt tree uses, never taken from a build job,
# whose host tools come from code that may be compromised: apk-tools 3 signs and
# verifies package indexes; usign, ucert and fwtool sign and verify firmware.
# `sign-tools --version` lists the four; `sign-tools <command>` runs a command
# (scripts/release-sign.sh) with them, and the few utilities it needs, on PATH.
{ pkgs }:
let
  inherit (pkgs) lib stdenv;

  # What OpenWrt's own packages of these tools pin: tests/unit/test_shared_facts.py
  # holds the file to the tree's makefiles, and pin-audit names what a newer
  # OpenWrt moved (failure-paths D20).
  pins = lib.importJSON ./openwrt-tools.json;

  # project <name>: the source of one of OpenWrt's own projects, at its pin.
  project =
    name:
    pkgs.fetchgit {
      url = "https://git.openwrt.org/project/${name}.git";
      rev = pins.${name}.revision;
      inherit (pins.${name}) hash;
    };

  # The OpenWrt commit the build is pinned to, whose patches apk takes.
  openwrt = lib.head (
    builtins.match ".*\nopenwrt +[^ ]+ +([0-9a-f]{40}) .*" (lib.readFile ../upstream.lock)
  );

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
