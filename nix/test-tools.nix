# System tests: emulator, image extraction, network sandbox peers (the emulated
# ISP and internet, the services' peers), and the shared libraries that
# uv-managed Python and manylinux wheels expect in an FHS layout. The test
# environment holds the build's packages as well (environments.nix).
{ pkgs, unstable }:
let
  # What no public binary cache holds, since this repository alone builds it so:
  # CI's host stage builds it, and every job that emulates takes that build
  # (tooling-hygiene D3, failure-paths D20).
  own = [
    # the emulator
    (import ./qemu.nix { pkgs = unstable; })
    # an ACME certificate authority (acme-certificates D8): Let's Encrypt's
    # test server
    (import ./pebble.nix { inherit pkgs; })
    # the release pipeline (r4s-release-pipeline D7): the signing tools the
    # sign job uses, the tests signing with keys of their own
    (import ./sign-tools.nix { inherit pkgs; })
  ];
in
{
  inherit own;
  packages =
    own
    ++ [
      unstable.uv
      unstable.dtc
      unstable.ubootTools
    ]
    ++ (with pkgs; [
      stdenv.cc.cc.lib
      # reads the images' EROFS, so at least as new as the tree's mkfs.erofs
      # (1.9.4), whose packed fragments an older one cannot extract
      erofs-utils
      # the build workflow's path list, which scripts/lib/runs.sh reads for
      # the release and cache scripts the tests run
      yq-go
      # boot partition reading (debugfs) and the network sandbox
      e2fsprogs
      iproute2
      iputils
      procps
      tcpdump
      dnsmasq
      # LAN clients take their address over DHCP; only this applet of
      # busybox, which would otherwise shadow coreutils in the FHS.
      (writeShellScriptBin "udhcpc" ''exec ${busybox}/bin/busybox udhcpc "$@"'')
      # the ISP: PPPoE in user mode, router advertisements, prefix delegation
      rp-pppoe
      ppp
      radvd
      kea
      # the internet: a socks5 exit and bulk transfers
      microsocks
      iperf3
      # the services' peers (r4s-services D10): a container registry and its
      # image tools, a tailnet's control server and a node, the WireGuard
      # peer's tools (its tunnel is the host kernel's) and an SMB client; the
      # registry's and headscale's test CA is the build's openssl
      distribution
      skopeo
      headscale
      tailscale
      wireguard-tools
      samba
      # the private configuration's tools, and a secret scanner for its history
      sops
      age
      gitleaks
      # the router's half of config-push, which the unit tests run on the host;
      # every job's shell has it already (quality-tools.nix)
      (import ./ucode.nix { inherit pkgs; })
      uci
      # the web pages drawn in a browser (general-tests D5): Playwright, a
      # Python dependency of the tests, drives it by its path
      chromium
    ])
    ++ import ./ssh.nix { inherit pkgs; };
}
